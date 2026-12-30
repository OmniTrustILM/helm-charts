"""Upgrade a running release from the published chart to the chart of the tree and check that its objects survive."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RELEASED_CHART = 'oci://hub.omnitrustregistry.com/ilm-helm/ilm'
KINDS = ('deployments,statefulsets,daemonsets,services,configmaps,secrets,serviceaccounts,roles,rolebindings,'
         'ingresses,persistentvolumeclaims,jobs,cronjobs,poddisruptionbudgets,horizontalpodautoscalers,'
         'networkpolicies,clusterroles,clusterrolebindings')
SELECTOR_KINDS = ('Deployment', 'StatefulSet', 'DaemonSet', 'Service')
LAST_EVENTS = 40


class UpgradeError(Exception):
    """The release is not in the state the next step needs."""


def snapshot(items, release, namespace):
    """The identity of the objects Helm owns for the release, by Kind/name."""
    result = {}
    for item in items:
        metadata = item['metadata']
        annotations = metadata.get('annotations', {})
        owner = (annotations.get('meta.helm.sh/release-name'), annotations.get('meta.helm.sh/release-namespace'))
        if owner != (release, namespace):
            continue
        record = {'uid': metadata['uid']}
        if item['kind'] in SELECTOR_KINDS:
            record['selector'] = item['spec'].get('selector')
        if item['kind'] == 'Service':
            record['clusterIP'] = item['spec'].get('clusterIP')
        result[f"{item['kind']}/{metadata['name']}"] = record
    return result


def compare(before, after):
    """Differences of the objects in both snapshots, then the objects that are gone and the new ones."""
    differences = [
        f'{key}: {field} changed from {json.dumps(value)} to {json.dumps(after[key][field])}'
        for key in sorted(before.keys() & after.keys())
        for field, value in before[key].items() if after[key][field] != value]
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


def wait_for_core(args):
    """Wait with kubectl, because the meaning of --wait differs between Helm 3 and Helm 4."""
    selector = f'{args.core_selector},app.kubernetes.io/instance={args.release}'
    workloads = read('kubectl', 'get', 'deployment,statefulset', '-n', args.namespace, '-l', selector,
                     '-o', 'name').split()
    if len(workloads) != 1:
        raise UpgradeError(f'Expected one Core workload for {selector}, found {workloads}')
    run('kubectl', 'rollout', 'status', workloads[0], '-n', args.namespace, '--timeout', args.timeout)


def upgrade_to_tree(args):
    """Build the dependencies in a copy, so the tree stays clean."""
    source = ROOT / args.chart
    with tempfile.TemporaryDirectory(prefix='ilm-upgrade-') as tmp:
        chart = Path(tmp) / source.name
        shutil.copytree(source, chart, ignore=shutil.ignore_patterns('*.tgz'))
        run(args.helm, 'dependency', 'build', str(chart))
        run(args.helm, 'upgrade', args.release, str(chart), '-n', args.namespace,
            '-f', str(ROOT / args.values), '--timeout', args.timeout)


def check_objects(before, after):
    differences, gone, new = compare(before, after)
    compared = len(before) - len(gone)
    changed = len({difference.split(':')[0] for difference in differences})
    log(f'Compared {compared} objects: {compared - changed} kept, {changed} changed')
    for title, lines in (('Changed', differences), ('Gone', gone), ('New', new)):
        for line in lines:
            log(f'  {title}: {line}')
    if not compared:
        raise UpgradeError('No object of the release was compared')
    if differences:
        raise UpgradeError('The upgrade recreated objects or changed their selector or cluster IP')


def test_upgrade(args):
    log(f'==> Install {RELEASED_CHART} {args.from_version}')
    run(args.helm, 'install', args.release, RELEASED_CHART, '--version', args.from_version, '-n', args.namespace,
        '-f', str(ROOT / args.values), '--timeout', args.timeout)
    wait_for_core(args)
    log('==> Record the objects of the release')
    before = record_objects(args)
    log(f'==> Upgrade to {args.chart}')
    upgrade_to_tree(args)
    wait_for_core(args)
    log('==> Compare the objects of the release')
    check_objects(before, record_objects(args))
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
    parser.add_argument('--values', default='charts/ilm/ci/develop-basic-values.yaml',
                        help='values file, relative to the repository root')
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
