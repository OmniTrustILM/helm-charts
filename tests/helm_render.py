"""Temporary chart renders with deterministic synthetic inputs; only charts released from other repositories are fetched from a registry."""
import atexit
import base64
import copy
from functools import lru_cache
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[1]
BASELINE = os.environ.get('ILM_COMPATIBILITY_BASELINE')
REPOSITORY_URL = 'https://github.com/OmniTrustILM/helm-charts.git'
ARCHIVE_SHA256 = '5a63c556841b4c920896ab59e82d3b7f3266325b162f21096b427a321dd1cb13'
HELM = os.environ.get('HELM_BIN', 'helm')
COMPONENTS = {
    'common-credential-provider': 'commonCredentialProvider',
    'email-notification-provider': 'emailNotificationProvider',
    'webhook-notification-provider': 'webhookNotificationProvider',
    'keystore-entity-provider': 'keystoreEntityProvider',
    'network-discovery-provider': 'networkDiscoveryProvider',
    'software-cryptography-provider': 'softwareCryptographyProvider',
    'ct-logs-discovery-provider': 'ctLogsDiscoveryProvider',
    'hashicorp-vault-connector': 'hashicorpVaultConnector',
    'pyadcs-connector': 'pyAdcsConnector',
    'otpki-connector': 'otpkiConnector',
}


def synthetic_values(chart):
    values = {
        'global': {
            'database': {'host': 'db.example.invalid', 'port': 5432, 'name': 'testdb',
                         'username': 'testuser', 'password': 'SYNTHETIC_DB_PASSWORD'},
            'keycloak': {'enabled': True, 'clientSecret': 'SYNTHETIC_OAUTH_SECRET'},
            'admin': {'username': 'testadmin', 'password': 'SYNTHETIC_REALM_PASSWORD'},
            'messaging': {key: ('testuser' if key.endswith('Username') or key == 'username'
                               else 'SYNTHETIC_MQ_PASSWORD')
                          for key in ('username', 'password', 'coreUsername', 'corePassword',
                                      'proxyUsername', 'proxyPassword', 'provisionerUsername',
                                      'provisionerPassword', 'timeQualityMonitorUsername',
                                      'timeQualityMonitorPassword')},
        },
        'keycloak': {'admin': {'username': 'masteradmin', 'password': 'SYNTHETIC_MASTER_PASSWORD'}},
        'smtp': {'username': 'smtpuser', 'password': 'SYNTHETIC_SMTP_PASSWORD'},
        'otpki': {'loginPasswordKey': 'SYNTHETIC_OTPKI_KEY'},
        'messaging': {'erlang': {'cookie': 'SYNTHETIC_MQ_COOKIE'}},
    }
    if chart == 'ilm':
        for alias in COMPONENTS.values():
            values[alias] = {'enabled': True}
        values['keycloakInternal'] = {'keycloak': values.pop('keycloak')}
        values['emailNotificationProvider']['smtp'] = values.pop('smtp')
        values['otpkiConnector']['otpki'] = values.pop('otpki')
        values['messagingService'] = {'messaging': values.pop('messaging')}
        values['global']['hostName'] = 'ilm.example.invalid'
        values['core'] = {'registerAdmin': {'enabled': False}, 'demo': {'enabled': True}}
    return values


def _has_commit(commit):
    return subprocess.run(['git', 'cat-file', '-e', f'{commit}^{{commit}}'], cwd=ROOT, capture_output=True).returncode == 0


def _extract_charts(commit, destination):
    """Unpack the charts folder of a commit. A shallow clone may lack the commit, so it is fetched once."""
    # A checkout made by `depends_on.py` has no remote, so the public repository is the second source.
    for source in ('origin', REPOSITORY_URL):
        if _has_commit(commit):
            break
        subprocess.run(['git', 'fetch', '--depth', '1', source, commit], cwd=ROOT, capture_output=True)
    if not _has_commit(commit):
        raise AssertionError(f'The commit {commit} is not in this clone; fetch it with: git fetch {REPOSITORY_URL} {commit}')
    data = subprocess.check_output(['git', 'archive', commit, 'charts'], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(destination, filter='data')


@lru_cache(maxsize=2)
def _tree(baseline):
    tmp = tempfile.TemporaryDirectory(prefix='ilm-chart-render-')
    atexit.register(tmp.cleanup)
    destination = Path(tmp.name)
    if baseline:
        if not BASELINE:
            raise AssertionError('Set ILM_COMPATIBILITY_BASELINE for release equivalence checks')
        _extract_charts(BASELINE, destination)
    else:
        shutil.copytree(ROOT / 'charts', destination / 'charts',
                        ignore=shutil.ignore_patterns('*.tgz'))
    return destination


@lru_cache(maxsize=None)
def _pull_oci(reference, version):
    """Pull a published chart once, without registry credentials."""
    tmp = tempfile.TemporaryDirectory(prefix='ilm-oci-chart-')
    atexit.register(tmp.cleanup)
    result = subprocess.run([HELM, 'pull', reference, '--version', version, '--untar', '--untardir', tmp.name],
                            capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(result.stderr)
    return Path(tmp.name) / reference.rsplit('/', 1)[1]


def _chart_overrides():
    """Checkouts to use instead of the published charts, by dependency name."""
    overrides = {}
    if os.environ.get('MCP_SERVER_CHART'):
        overrides['mcp-server'] = os.environ['MCP_SERVER_CHART']
    entries = os.environ.get('ILM_CHART_OVERRIDES')
    for entry in entries.split(',') if entries else ():
        name, _, path = entry.partition('=')
        if not name or not path:
            raise AssertionError(f'ILM_CHART_OVERRIDES takes name=/path entries, got {entry!r}')
        overrides[name] = path
    if not overrides:
        return overrides
    umbrella = yaml.safe_load((ROOT / 'charts' / 'ilm' / 'Chart.yaml').read_text())
    names = {dependency['name'] for dependency in umbrella['dependencies']}
    for name, path in overrides.items():
        if name not in names:
            # Ignoring it would pass the tests without the chart they are meant to test.
            raise AssertionError(f'The override {name}={path} names no dependency of charts/ilm/Chart.yaml; '
                                 "use the dependency's name, not its alias")
        if not (Path(path) / 'Chart.yaml').is_file():
            raise AssertionError(f'The override of {name} has no Chart.yaml in {path}')
        if Path(path).is_symlink() or any(child.is_symlink() for child in Path(path).rglob('*')):
            # The checkout may come from a pull request, and a link could bring any file of the machine into the chart.
            raise AssertionError(f'The override of {name} has a symbolic link in {path}')
    return overrides


def _fetch_oci(dependency, target, baseline):
    """Unpack a chart released from another repository and return its version."""
    # The baseline is the published state, so a checkout never replaces a chart there.
    override = None if baseline else _chart_overrides().get(dependency['name'])
    if not override:
        source = _pull_oci(f"{dependency['repository']}/{dependency['name']}", dependency['version'])
        shutil.copytree(source, target, dirs_exist_ok=True)
        return dependency['version']
    shutil.copytree(override, target, dirs_exist_ok=True)
    metadata = yaml.safe_load((target / 'Chart.yaml').read_text())
    if metadata.get('dependencies') and not any((target / 'charts').glob('*')):
        # A pulled chart brings its dependencies, a checkout usually does not.
        result = subprocess.run([HELM, 'dependency', 'build', str(target)], capture_output=True, text=True)
        if result.returncode:
            raise AssertionError(result.stderr)
    return metadata['version']


@lru_cache(maxsize=None)
def _build(chart, baseline):
    path = _tree(baseline) / 'charts' / chart
    if not (path / 'Chart.yaml').exists():
        # Released from its own repository: the umbrella's dependency names the registry and the version.
        umbrella = yaml.safe_load((path.parent / 'ilm' / 'Chart.yaml').read_text())
        _fetch_oci(next(d for d in umbrella['dependencies'] if d['name'] == chart), path, baseline)
        return path
    metadata = yaml.safe_load((path / 'Chart.yaml').read_text())
    for dependency in metadata.get('dependencies', []):
        repository = dependency.get('repository', '')
        target = path / 'charts' / dependency['name']
        if repository.startswith('oci://'):
            version = _fetch_oci(dependency, target, baseline)
            if version != dependency['version']:
                # Helm takes an unpacked chart for the dependency, with its alias and condition, only when its version
                # satisfies the pinned one.
                dependency['version'] = version
                (path / 'Chart.yaml').write_text(yaml.safe_dump(metadata, sort_keys=False))
            continue
        if not repository.startswith('file://../'):
            raise AssertionError('Tests require file:// or oci:// chart dependencies')
        source = _build(repository.removeprefix('file://../'), baseline)
        # Helm accepts unpacked dependencies. Use actual chart sources while
        # avoiding repeated compression of the local charts in render tests.
        shutil.copytree(source, target, dirs_exist_ok=True)
    return path


def _render_path(path, values, options=(), release='czertainly-develop'):
    with tempfile.TemporaryDirectory(prefix='ilm-synthetic-values-') as tmp:
        inputs = Path(tmp) / 'values.yaml'
        inputs.write_text(yaml.safe_dump(values))
        result = subprocess.run([HELM, 'template', release, str(path),
                                 '--namespace', 'czertainly-develop', '--kube-version', '1.30.14',
                                 '-f', str(inputs), *options], capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(result.stderr)
    return [obj for obj in yaml.safe_load_all(result.stdout) if obj]


def chart_path(chart):
    """The chart with its dependencies unpacked, as the renders use it."""
    return _build(chart, False)


@lru_cache(maxsize=None)
def commit_charts(commit):
    """The charts folder of a commit, without the dependencies of the charts."""
    tmp = tempfile.TemporaryDirectory(prefix='ilm-commit-charts-')
    atexit.register(tmp.cleanup)
    _extract_charts(commit, tmp.name)
    return Path(tmp.name) / 'charts'


@lru_cache(maxsize=None)
def _build_commit(commit):
    """The ILM chart of a commit with the versions and the dependencies of the tree.

    Only a difference of the templates and the values is left then, not one of a version.
    """
    tree = chart_path('ilm')
    current = yaml.safe_load((tree / 'Chart.yaml').read_text())
    versions = {dependency['name']: dependency['version'] for dependency in current['dependencies']}
    tmp = tempfile.TemporaryDirectory(prefix='ilm-commit-chart-')
    atexit.register(tmp.cleanup)
    path = Path(tmp.name) / 'ilm'
    shutil.copytree(commit_charts(commit) / 'ilm', path)
    metadata = yaml.safe_load((path / 'Chart.yaml').read_text())
    metadata.update(version=current['version'], appVersion=current['appVersion'])
    for dependency in metadata['dependencies']:
        dependency['version'] = versions[dependency['name']]
        shutil.copytree(tree / 'charts' / dependency['name'], path / 'charts' / dependency['name'])
    (path / 'Chart.yaml').write_text(yaml.safe_dump(metadata, sort_keys=False))
    return path


def render_commit(commit, values):
    """Render the ILM chart of a commit with the versions and the dependencies of the tree."""
    return _render_path(_build_commit(commit), values)


def render(chart, values, *, baseline=False, skip_schema=False):
    """Render a chart; with skip_schema the values reach the templates without the check against the schemas."""
    return _render_path(_build(chart, baseline), values, ('--skip-schema-validation',) if skip_schema else ())


def render_upgrade(chart, values):
    """Render a chart as `helm upgrade` does, but with the revision 1 of `helm template`."""
    return _render_path(_build(chart, False), values, ('--is-upgrade',))


def render_release(release, values):
    """Render the ILM chart with another release name."""
    return _render_path(_build('ilm', False), values, release=release)


def lint(chart, values_file):
    """Run `helm lint` with a values file and return whether it passed and what it printed."""
    result = subprocess.run([HELM, 'lint', str(chart_path(chart)), '-f', str(values_file)],
                            capture_output=True, text=True)
    return result.returncode == 0, result.stdout + result.stderr


def render_public_archive(values):
    source = Path(os.environ['ILM_BASELINE_CHART_ARCHIVE'])
    assert hashlib.sha256(source.read_bytes()).hexdigest() == ARCHIVE_SHA256
    with tempfile.TemporaryDirectory(prefix='ilm-public-baseline-') as tmp:
        with tarfile.open(source) as archive:
            archive.extractall(tmp, filter='data')
        return _render_path(Path(tmp) / 'ilm', values)


def object_by_name(objects, kind, name):
    matching = [obj for obj in objects if obj['kind'] == kind and obj['metadata']['name'] == name]
    if len(matching) != 1:
        raise AssertionError(f'Expected one {kind}/{name}, found {len(matching)}')
    return matching[0]


def connectors_jobs(objects):
    """The Jobs that register the connectors. Their name ends with a hash, so the label of their pod finds them."""
    return [obj for obj in objects if obj['kind'] == 'Job' and obj['spec']['template']['metadata'].get(
        'labels', {}).get('app.kubernetes.io/component') == 'register-connectors']


def legacy_contract(objects):
    result = copy.deepcopy(objects)
    changed_names = set(COMPONENTS) | set(COMPONENTS.values()) | {
        'ilm', 'api-gateway-kong', 'apiGateway', 'auth-service', 'authService', 'pg-bouncer', 'pgBouncer',
        'keycloak-internal', 'keycloakInternal', 'scheduler-service', 'schedulerService',
        'messaging-rabbitmq', 'messagingService', 'provisioning-rabbitmq', 'provisioningRabbitMq',
    }

    def normalize(value):
        if isinstance(value, dict):
            # Package labels on both resources and Pod templates change on a
            # chart-only release. Selectors and every other field are compared.
            labels = value.get('metadata', {}).get('labels', {})
            if any(labels.get('helm.sh/chart', '').startswith(name + '-') for name in changed_names):
                labels.pop('helm.sh/chart', None)
            for child in value.values():
                normalize(child)
        elif isinstance(value, list):
            for child in value:
                normalize(child)

    for job in connectors_jobs(result):
        # The hash at the end covers the package label of the Pod.
        job['metadata']['name'] = job['metadata']['name'].rpartition('-')[0]
    normalize(result)
    return sorted(result, key=lambda obj: (obj['kind'], obj['metadata']['name']))


def assert_no_credential_sentinels(testcase, objects, sentinels):
    text = json.dumps(objects, sort_keys=True)
    decoded = []
    for obj in objects:
        if obj['kind'] == 'Secret':
            decoded.extend(base64.b64decode(value).decode(errors='replace')
                           for value in obj.get('data', {}).values())
    for sentinel in sentinels:
        testcase.assertNotIn(sentinel, text)
        for value in decoded:
            testcase.assertNotIn(sentinel, value)
