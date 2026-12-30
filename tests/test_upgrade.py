import contextlib
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest import mock

import upgrade

NAMESPACE = 'test-ns'
RELEASE = 'test-release'
SELECTOR = {'app.kubernetes.io/name': 'platform-core'}


def item(kind, name, spec=None, uid='uid-1', release=RELEASE, namespace=NAMESPACE):
    annotations = {'meta.helm.sh/release-name': release, 'meta.helm.sh/release-namespace': namespace}
    return {'kind': kind, 'metadata': {'name': name, 'uid': uid, 'annotations': annotations}, 'spec': spec or {}}


def service(uid='uid-1', selector=None, cluster_ip='10.0.0.1'):
    return item('Service', 'core-service', {'selector': selector or SELECTOR, 'clusterIP': cluster_ip}, uid)


class SnapshotTest(unittest.TestCase):
    def snapshot(self, *items):
        return upgrade.snapshot(items, RELEASE, NAMESPACE)

    def test_records_the_identity_of_each_kind(self):
        selector = {'matchLabels': SELECTOR}
        self.assertEqual(
            self.snapshot(item('Deployment', 'core', {'selector': selector}), service(), item('Secret', 'core')),
            {'Deployment/core': {'uid': 'uid-1', 'selector': selector},
             'Service/core-service': {'uid': 'uid-1', 'selector': SELECTOR, 'clusterIP': '10.0.0.1'},
             'Secret/core': {'uid': 'uid-1'}})

    def test_ignores_objects_outside_the_release(self):
        self.assertEqual(self.snapshot(
            {'kind': 'ReplicaSet', 'metadata': {'name': 'core-1', 'uid': 'uid-2'}},
            item('Service', 'other', release='other'),
            item('ClusterRole', 'other', namespace='other')), {})


class CompareTest(unittest.TestCase):
    def compare(self, before, after):
        return upgrade.compare(*(upgrade.snapshot(items, RELEASE, NAMESPACE) for items in (before, after)))

    def test_identical_objects_have_no_difference(self):
        self.assertEqual(self.compare([service()], [service()]), ([], [], []))

    def test_changed_uid(self):
        differences, _, _ = self.compare([service()], [service(uid='uid-2')])
        self.assertEqual(differences, ['Service/core-service: uid changed from "uid-1" to "uid-2"'])

    def test_changed_selector(self):
        differences, _, _ = self.compare([service()], [service(selector={'app': 'new'})])
        self.assertEqual(differences, ['Service/core-service: selector changed from '
                                       '{"app.kubernetes.io/name": "platform-core"} to {"app": "new"}'])

    def test_changed_cluster_ip(self):
        differences, _, _ = self.compare([service()], [service(cluster_ip='10.0.0.2')])
        self.assertEqual(differences, ['Service/core-service: clusterIP changed from "10.0.0.1" to "10.0.0.2"'])

    def test_gone_and_new_objects_are_not_differences(self):
        self.assertEqual(self.compare([item('Secret', 'old')], [item('Secret', 'new')]),
                         ([], ['Secret/old'], ['Secret/new']))


class FlowTest(unittest.TestCase):
    def run_main(self, after=None, failing=None, workloads='deployment.apps/core\n'):
        """Run the script against fake tools; `failing` is the helm subcommand that fails."""
        self.commands = []
        snapshots = iter([[service()], [after or service()]])

        def fake_run(command, **kwargs):
            self.commands.append(command)
            output = ''
            if command[:2] == ['kubectl', 'get'] and command[-1] == 'json':
                output = json.dumps({'items': next(snapshots)})
            elif command[:2] == ['kubectl', 'get'] and command[-1] == 'name':
                output = workloads
            code = int(command[0] == 'test-helm' and command[1] == failing)
            if code and kwargs.get('check'):
                raise subprocess.CalledProcessError(code, command)
            return subprocess.CompletedProcess(command, code, output)

        log = io.StringIO()
        with mock.patch.object(upgrade.subprocess, 'run', fake_run), contextlib.redirect_stdout(log):
            code = upgrade.main(['--helm', 'test-helm', '--namespace', NAMESPACE, '--release', RELEASE,
                                 '--values', 'my-values.yaml', '--chart', 'charts/ilm'])
        self.log = log.getvalue()
        return code

    def helm_commands(self):
        return [command for command in self.commands if command[0] == 'test-helm']

    def test_runs_the_helm_commands_in_order(self):
        self.assertEqual(self.run_main(), 0)
        commands = self.helm_commands()
        self.assertEqual([command[1] for command in commands],
                         ['install', 'dependency', 'upgrade', 'test', 'rollback', 'uninstall'])
        for command in commands:
            if command[1] != 'dependency':
                self.assertEqual(command[2], RELEASE)
                self.assertEqual(command[command.index('-n') + 1], NAMESPACE)
            if command[1] in ('install', 'upgrade'):
                self.assertEqual(command[command.index('-f') + 1], str(upgrade.ROOT / 'my-values.yaml'))
        self.assertEqual(commands[0][3:6], [upgrade.RELEASED_CHART, '--version', '2.21.0'])
        self.assertEqual(sum(command[:3] == ['kubectl', 'rollout', 'status'] for command in self.commands), 3)

    def test_upgrades_from_a_copy_of_the_chart(self):
        self.run_main()
        _, build, upgraded = self.helm_commands()[:3]
        self.assertEqual(build[3], upgraded[3])
        self.assertFalse(Path(build[3]).is_relative_to(upgrade.ROOT))

    def test_difference_fails_before_helm_test(self):
        self.assertEqual(self.run_main(after=service(uid='uid-2')), 1)
        self.assertEqual(self.helm_commands()[-1][1], 'upgrade')
        self.assertIn('Service/core-service: uid changed', self.log)

    def test_failing_command_prints_the_state_of_the_namespace(self):
        self.assertEqual(self.run_main(failing='upgrade'), 1)
        self.assertEqual(self.helm_commands()[-1][1], 'upgrade')
        self.assertIn(['kubectl', 'get', 'pods', '-n', NAMESPACE], self.commands)

    def test_core_must_be_exactly_one_workload(self):
        for workloads in ('', 'deployment.apps/core\nstatefulset.apps/core\n'):
            with self.subTest(workloads=workloads):
                self.assertEqual(self.run_main(workloads=workloads), 1)
                self.assertEqual(len(self.helm_commands()), 1)


if __name__ == '__main__':
    unittest.main()
