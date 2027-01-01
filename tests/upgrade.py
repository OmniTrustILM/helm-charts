"""Upgrade a running release from the published chart to the chart of the tree and check that its objects survive.

The chart of the tree must refuse the values of the published chart without a change to the release, and take them once
they are converted. It must also refuse each variant of the converted values with one setting that it no longer takes, or
without one that it now needs.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[1]
RELEASED_CHART = 'oci://hub.omnitrustregistry.com/ilm-helm/ilm'
KINDS = ('deployments,statefulsets,daemonsets,services,configmaps,secrets,serviceaccounts,roles,rolebindings,'
         'ingresses,persistentvolumeclaims,jobs,cronjobs,poddisruptionbudgets,horizontalpodautoscalers,'
         'networkpolicies,clusterroles,clusterrolebindings')
IDENTITY_FIELDS = ('uid', 'selector', 'clusterIP')
ALL_FIELDS = (*IDENTITY_FIELDS, 'resourceVersion')
SELECTOR_KINDS = ('Deployment', 'StatefulSet', 'DaemonSet', 'Service')
LAST_EVENTS = 40
# The key image with its new place in an error, in the form of the schema or of the template check
OLD_LAYOUT_ERROR = r'\bimage\b.*\bmoved to core\.image\b'
# In place of a value: the key is taken out
NO_VALUE = object()
AUTH_TLS_SECRET = 'nginx.ingress.kubernetes.io/auth-tls-secret'
# Changes of the converted values that the chart must refuse: the path, the value and what the error must say
REFUSED_SETTINGS = (
    (('apiGateway', 'autoscaling', 'minReplicas'), 2,
     r'\bapiGateway[./]autoscaling[./]minReplicas\b.*\bremoved, '),
    (('ingress', 'class'), NO_VALUE, r'\brequires ingress\.class\b.*\bdefault was nginx\b'),
    (('ingress', 'annotations', AUTH_TLS_SECRET), NO_VALUE, rf'(?m)^ *{re.escape(AUTH_TLS_SECRET)}: '),
    (('core', 'demo', 'enabled'), NO_VALUE,
     r'\bglobal\.trusted\.certificates holds a test certificate\b.*\bset core\.demo\.enabled to true\b'),
)


class UpgradeError(Exception):
    """The release is not in the state the next step needs."""


def snapshot(items, release, namespace):
    """The identity and version of the objects Helm owns for the release, by Kind/name."""
    result = {}
    for item in items:
        metadata = item['metadata']
        annotations = metadata.get('annotations', {})
        owner = (annotations.get('meta.helm.sh/release-name'), annotations.get('meta.helm.sh/release-namespace'))
        if owner != (release, namespace):
            continue
        record = {'uid': metadata['uid'], 'resourceVersion': metadata['resourceVersion']}
        if item['kind'] in SELECTOR_KINDS:
            record['selector'] = item['spec'].get('selector')
        if item['kind'] == 'Service':
            record['clusterIP'] = item['spec'].get('clusterIP')
        result[f"{item['kind']}/{metadata['name']}"] = record
    return result


def compare(before, after, fields=IDENTITY_FIELDS):
    """Differences of the objects in both snapshots, then the objects that are gone and the new ones."""
    differences = [
        f'{key}: {field} changed from {json.dumps(value)} to {json.dumps(after[key][field])}'
        for key in sorted(before.keys() & after.keys())
        for field, value in before[key].items() if field in fields and after[key][field] != value]
    return differences, sorted(before.keys() - after.keys()), sorted(after.keys() - before.keys())


def log(message):
    # Flushed, so the log keeps its order with the output the tools write directly.
    print(message, flush=True)


def run(*command):
    subprocess.run(list(command), check=True)


def read(*command):
    return subprocess.run(list(command), check=True, stdout=subprocess.PIPE, text=True).stdout


def record_objects(args):
    items = json.loads(read('kubectl', 'get', KINDS, '-n', args.namespace, '-o', 'json'))['items']
    return snapshot(items, args.release, args.namespace)


def read_history(args):
    return json.loads(read(args.helm, 'history', args.release, '-n', args.namespace, '-o', 'json'))


def wait_for_all_workloads(args):
    """A workload that is still starting gets new resource versions without an upgrade."""
    run('kubectl', 'rollout', 'status', 'deployment,statefulset', '-n', args.namespace,
        '-l', f'app.kubernetes.io/instance={args.release}', '--timeout', args.timeout)


def wait_for_core(args):
    """Wait with kubectl, because the meaning of --wait differs between Helm 3 and Helm 4."""
    selector = f'{args.core_selector},app.kubernetes.io/instance={args.release}'
    workloads = read('kubectl', 'get', 'deployment,statefulset', '-n', args.namespace, '-l', selector,
                     '-o', 'name').split()
    if len(workloads) != 1:
        raise UpgradeError(f'Expected one Core workload for {selector}, found {workloads}')
    run('kubectl', 'rollout', 'status', workloads[0], '-n', args.namespace, '--timeout', args.timeout)


def build_chart(args, directory):
    """Build the dependencies in a copy, so the tree stays clean."""
    source = ROOT / args.chart
    chart = directory / source.name
    shutil.copytree(source, chart, ignore=shutil.ignore_patterns('*.tgz'))
    run(args.helm, 'dependency', 'build', str(chart))
    return chart


def convert_values(args, chart, directory):
    converted = directory / 'converted-values.yaml'
    converted.write_text(read(sys.executable, str(chart / 'migrate-values.py'), str(ROOT / args.values)))
    return converted


def change_values(values, path, value, directory):
    """Write a copy of the values file with another value at the path, or without the key."""
    changed = yaml.safe_load(values.read_text()) or {}
    *parents, key = path
    node = changed
    for parent in parents:
        node = node.setdefault(parent, {})
    if value is NO_VALUE:
        # A missing key is an error here: the variant would be the converted file itself.
        del node[key]
    else:
        node[key] = value
    file = directory / 'refused-values.yaml'
    file.write_text(yaml.safe_dump(changed))
    return file


def upgrade_command(args, chart, values):
    return [args.helm, 'upgrade', args.release, str(chart), '-n', args.namespace, '-f', str(values),
            '--timeout', args.timeout]


def compare_and_log(before, after, fields=IDENTITY_FIELDS):
    differences, gone, new = compare(before, after, fields)
    compared = len(before) - len(gone)
    changed = len({difference.split(':')[0] for difference in differences})
    log(f'Compared {compared} objects: {compared - changed} kept, {changed} changed')
    for title, lines in (('Changed', differences), ('Gone', gone), ('New', new)):
        for line in lines:
            log(f'  {title}: {line}')
    if not compared:
        raise UpgradeError('No object of the release was compared')
    return differences, gone, new


def check_values_are_refused(args, chart, before, name, values, expected):
    """The upgrade must stop before it changes anything, with an error that has the expected text (a pattern)."""
    log(f'==> Upgrade to {args.chart} with {name}, which it must refuse')
    history = read_history(args)
    result = subprocess.run(upgrade_command(args, chart, values),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    log(result.stdout)
    if result.returncode == 0:
        raise UpgradeError(f'The chart accepted {name}')
    if not re.search(expected, result.stdout):
        raise UpgradeError(f'The error about {name} does not match {expected}')
    if read_history(args) != history:
        raise UpgradeError('The refused upgrade changed the history of the release')
    if any(compare_and_log(before, record_objects(args), ALL_FIELDS)):
        raise UpgradeError('The refused upgrade changed the objects of the release')


def test_upgrade(args):
    log(f'==> Install {RELEASED_CHART} {args.from_version}')
    run(args.helm, 'install', args.release, RELEASED_CHART, '--version', args.from_version, '-n', args.namespace,
        '-f', str(ROOT / args.values), '--timeout', args.timeout)
    wait_for_core(args)
    wait_for_all_workloads(args)
    log('==> Record the objects of the release')
    before = record_objects(args)
    with tempfile.TemporaryDirectory(prefix='ilm-upgrade-') as tmp:
        chart = build_chart(args, Path(tmp))
        check_values_are_refused(args, chart, before, 'the old values', ROOT / args.values, OLD_LAYOUT_ERROR)
        converted = convert_values(args, chart, Path(tmp))
        for path, value, expected in REFUSED_SETTINGS:
            preposition = 'without' if value is NO_VALUE else 'with'
            check_values_are_refused(args, chart, before, f'the converted values {preposition} {".".join(path)}',
                                     change_values(converted, path, value, Path(tmp)), expected)
        log(f'==> Upgrade to {args.chart} with the converted values')
        run(*upgrade_command(args, chart, converted))
    wait_for_core(args)
    log('==> Compare the objects of the release')
    differences, gone, _ = compare_and_log(before, record_objects(args))
    if differences:
        raise UpgradeError('The upgrade recreated objects or changed their selector or cluster IP')
    lost = [key for key in gone if key.startswith('Ingress/')]
    if lost:
        raise UpgradeError(f'The upgrade removed {", ".join(lost)}')
    log('==> Run the chart tests')
    run(args.helm, 'test', args.release, '-n', args.namespace, '--timeout', args.timeout)
    log('==> Roll back to the installed version')
    run(args.helm, 'rollback', args.release, '1', '-n', args.namespace, '--timeout', args.timeout)
    wait_for_core(args)
    log('==> Uninstall the release')
    run(args.helm, 'uninstall', args.release, '-n', args.namespace)


def print_state(namespace):
    """Best effort: a failure here must not hide the one that is reported."""
    subprocess.run(['kubectl', 'get', 'pods', '-n', namespace])
    events = subprocess.run(['kubectl', 'get', 'events', '-n', namespace, '--sort-by', '.lastTimestamp'],
                            stdout=subprocess.PIPE, text=True).stdout
    log('\n'.join(events.splitlines()[-LAST_EVENTS:]))


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--helm', required=True, help='Helm binary')
    parser.add_argument('--from-version', default='2.21.0', help='published version to upgrade from')
    parser.add_argument('--chart', default='charts/ilm', help='chart to upgrade to, relative to the repository root')
    parser.add_argument('--values', default='tests/values/old-layout-values.yaml',
                        help='values file for the published version, relative to the repository root; it is in the old '
                             'layout, sets image and the Ingress, and has the test CA in '
                             'global.trusted.certificates with core.demo.enabled; the upgrade takes a converted copy')
    parser.add_argument('--namespace', default='ilm-upgrade', help='existing namespace with the image pull secret')
    parser.add_argument('--release', default='ilm')
    parser.add_argument('--core-selector', default='app.kubernetes.io/name=platform-core')
    parser.add_argument('--timeout', default='15m')
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        test_upgrade(args)
    except (subprocess.CalledProcessError, UpgradeError) as error:
        log(f'FAILED: {error}')
        print_state(args.namespace)
        return 1
    log('PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
