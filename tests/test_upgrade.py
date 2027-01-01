import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

import yaml

import upgrade

NAMESPACE = 'test-ns'
RELEASE = 'test-release'
SELECTOR = {'app.kubernetes.io/name': 'platform-core'}
SCHEMA_ERROR = "- at '/image': value must be 'moved to core.image, see https://example.com/note'"
REFUSED_KEY = 'apiGateway.autoscaling.minReplicas'
VARIANT_ERROR = "- at '/apiGateway/autoscaling/minReplicas': value must be 'removed, no template read it'"
# What the chart says about each variant, in the order of the settings
VARIANT_ERRORS = (VARIANT_ERROR, '  ingress.enabled (true) requires ingress.class, the name. The former default was nginx.',
                  f'  lacks these annotations:\n\n    {upgrade.AUTH_TLS_SECRET}: "x"\n',
                  'global.trusted.certificates holds a test certificate. For a demo, set core.demo.enabled to true')
INGRESS = {'enabled': True, 'class': 'nginx', 'annotations': {upgrade.AUTH_TLS_SECRET: 'x', 'other': 'y'}}
CONVERTED = {'core': {'image': {'tag': 'x'}, 'demo': {'enabled': True}},
             'apiGateway': {'autoscaling': {'enabled': False}}, 'ingress': INGRESS}
INSTALLED = [{'revision': 1, 'status': 'deployed'}]
OLD_VALUES = str(upgrade.ROOT / 'my-values.yaml')


def item(kind, name, spec=None, uid='uid-1', release=RELEASE, namespace=NAMESPACE, version='1'):
    annotations = {'meta.helm.sh/release-name': release, 'meta.helm.sh/release-namespace': namespace}
    metadata = {'name': name, 'uid': uid, 'resourceVersion': version, 'annotations': annotations}
    return {'kind': kind, 'metadata': metadata, 'spec': spec or {}}


def service(uid='uid-1', selector=None, cluster_ip='10.0.0.1', version='1'):
    spec = {'selector': selector or SELECTOR, 'clusterIP': cluster_ip}
    return item('Service', 'core-service', spec, uid, version=version)


class SnapshotTest(unittest.TestCase):
    def snapshot(self, *items):
        return upgrade.snapshot(items, RELEASE, NAMESPACE)

    def test_records_the_identity_of_each_kind(self):
        selector = {'matchLabels': SELECTOR}
        common = {'uid': 'uid-1', 'resourceVersion': '1'}
        self.assertEqual(
            self.snapshot(item('Deployment', 'core', {'selector': selector}), service(), item('Secret', 'core')),
            {'Deployment/core': {**common, 'selector': selector},
             'Service/core-service': {**common, 'selector': SELECTOR, 'clusterIP': '10.0.0.1'},
             'Secret/core': common})

    def test_ignores_objects_outside_the_release(self):
        self.assertEqual(self.snapshot(
            {'kind': 'ReplicaSet', 'metadata': {'name': 'core-1', 'uid': 'uid-2'}},
            item('Service', 'other', release='other'),
            item('ClusterRole', 'other', namespace='other')), {})


class CompareTest(unittest.TestCase):
    def compare(self, before, after, **options):
        return upgrade.compare(*(upgrade.snapshot(items, RELEASE, NAMESPACE) for items in (before, after)), **options)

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

    def test_changed_resource_version_counts_only_on_request(self):
        before, after = [service()], [service(version='2')]
        self.assertEqual(self.compare(before, after), ([], [], []))
        differences, _, _ = self.compare(before, after, fields=upgrade.ALL_FIELDS)
        self.assertEqual(differences, ['Service/core-service: resourceVersion changed from "1" to "2"'])

    def test_gone_and_new_objects_are_not_differences(self):
        self.assertEqual(self.compare([item('Secret', 'old')], [item('Secret', 'new')]),
                         ([], ['Secret/old'], ['Secret/new']))


class ExpectedErrorTest(unittest.TestCase):
    def test_messages_of_the_schema_and_of_the_template(self):
        for output in (SCHEMA_ERROR, 'Error: execution error\n\n  image: moved to core.image\n'):
            with self.subTest(output=output):
                self.assertRegex(output, upgrade.OLD_LAYOUT_ERROR)
        self.assertEqual(len(VARIANT_ERRORS), len(upgrade.REFUSED_SETTINGS))
        patterns = [pattern for _, _, pattern in upgrade.REFUSED_SETTINGS]
        self.assertRegex(f'  {REFUSED_KEY}: removed, no template read it', patterns[0])
        for index, output in enumerate(VARIANT_ERRORS):
            for other, pattern in enumerate(patterns):
                with self.subTest(output=output, pattern=pattern):
                    (self.assertRegex if index == other else self.assertNotRegex)(output, pattern)

    def test_other_output(self):
        for output in ('', 'Error: context deadline exceeded', '  opa: moved to core.opa',
                       "- at '/image': additional properties not allowed",
                       'image pull failed\n  other: moved to core.image'):
            with self.subTest(output=output):
                self.assertNotRegex(output, upgrade.OLD_LAYOUT_ERROR)


class FlowTest(unittest.TestCase):
    def run_main(self, after=None, failing=None, workloads='deployment.apps/core\n', refusal=SCHEMA_ERROR,
                 after_refusal=None, history_after_refusal=None, variant_refusals=VARIANT_ERRORS,
                 after_variant=None, history_after_variant=None, before=None):
        """Run the script against fake tools.

        `failing` is the helm subcommand that fails; for `upgrade` it is the one with the converted values.
        Without a `refusal` the chart accepts the old values, and a variant without one in `variant_refusals`.
        `after_variant` and `history_after_variant` are what the first variant leaves. `before` are the objects of the
        installed release, and `after` is the only one after the upgrade.
        """
        self.commands = []
        self.variants = []
        refusals = iter(variant_refusals)
        others = len(VARIANT_ERRORS) - 1
        before = before or [service()]
        snapshots = iter([before, after_refusal or before, after_variant or before, *[before] * others,
                          [after or service()]])
        histories = iter([INSTALLED, history_after_refusal or INSTALLED,
                          INSTALLED, history_after_variant or INSTALLED, *[INSTALLED] * (2 * others)])

        def answer(command):
            """The exit code and the output of a command."""
            if command[:2] == ['kubectl', 'get'] and command[-1] == 'json':
                return 0, json.dumps({'items': next(snapshots)})
            if command[:2] == ['kubectl', 'get'] and command[-1] == 'name':
                return 0, workloads
            if command[:2] == ['test-helm', 'history']:
                return 0, json.dumps(next(histories))
            if command[:2] == ['test-helm', 'upgrade'] and OLD_VALUES in command:
                return int(refusal is not None), refusal or ''
            if command[:2] == ['test-helm', 'upgrade'] and command[command.index('-f') + 1].endswith('refused-values.yaml'):
                self.variants.append(yaml.safe_load(Path(command[command.index('-f') + 1]).read_text()))
                refused = next(refusals)
                return int(refused is not None), refused or ''
            if command[0] == sys.executable:
                return 0, yaml.safe_dump(CONVERTED)
            return int(command[:2] == ['test-helm', failing]), ''

        def fake_run(command, **kwargs):
            self.commands.append(command)
            code, output = answer(command)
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
        """The helm commands without those that only read."""
        return [command for command in self.commands if command[0] == 'test-helm' and command[1] != 'history']

    def test_runs_the_helm_commands_in_order(self):
        self.assertEqual(self.run_main(), 0)
        commands = self.helm_commands()
        self.assertEqual([command[1] for command in commands],
                         ['install', 'dependency', *['upgrade'] * (len(VARIANT_ERRORS) + 2), 'test', 'rollback', 'uninstall'])
        for command in commands:
            if command[1] != 'dependency':
                self.assertEqual(command[2], RELEASE)
                self.assertEqual(command[command.index('-n') + 1], NAMESPACE)
        self.assertEqual(commands[0][3:6], [upgrade.RELEASED_CHART, '--version', '2.21.0'])
        core_rollouts = [command for command in self.commands
                         if command[:4] == ['kubectl', 'rollout', 'status', 'deployment.apps/core']]
        self.assertEqual(len(core_rollouts), 3)

    def test_upgrades_from_a_copy_of_the_chart(self):
        self.run_main()
        build = self.helm_commands()[1]
        upgrades = [command for command in self.helm_commands() if command[1] == 'upgrade']
        self.assertEqual({command[3] for command in upgrades}, {build[3]})
        self.assertFalse(Path(build[3]).is_relative_to(upgrade.ROOT))

    def test_only_the_last_upgrade_has_the_converted_values(self):
        self.run_main()
        files = [command[command.index('-f') + 1] for command in self.helm_commands() if '-f' in command]
        self.assertEqual(files[:2], [OLD_VALUES] * 2)
        self.assertEqual([Path(file).name for file in files[2:]], [*['refused-values.yaml'] * len(VARIANT_ERRORS), 'converted-values.yaml'])
        converter = next(command for command in self.commands if command[0] == sys.executable)
        self.assertEqual([Path(converter[1]).name, converter[2]], ['migrate-values.py', OLD_VALUES])

    def test_log_shows_the_message_about_the_old_key(self):
        self.run_main()
        self.assertIn(SCHEMA_ERROR, self.log)

    def test_old_values_must_be_refused_without_a_change(self):
        history = [*INSTALLED, {'revision': 2, 'status': 'failed'}]
        cases = {
            'accepted': ({'refusal': None}, 'accepted the old values'),
            'other error': ({'refusal': 'Error: timeout'}, 'The error about the old values does not match'),
            'new revision': ({'history_after_refusal': history}, 'changed the history of the release'),
            'changed object': ({'after_refusal': [service(version='2')]}, 'changed the objects of the release'),
            'new object': ({'after_refusal': [service(), item('Secret', 'new')]}, 'changed the objects of the release'),
            'no object left': ({'after_refusal': [item('Secret', 'new')]}, 'No object of the release was compared'),
        }
        for name, (options, message) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.run_main(**options), 1)
                self.assertIn(message, self.log)
                self.assertEqual([command[1] for command in self.helm_commands()], ['install', 'dependency', 'upgrade'])

    def test_variant_is_the_converted_file_with_one_change(self):
        self.run_main()
        self.assertEqual(self.variants, [
            {**CONVERTED, 'apiGateway': {'autoscaling': {'enabled': False, 'minReplicas': 2}}},
            {**CONVERTED, 'ingress': {'enabled': True, 'annotations': INGRESS['annotations']}},
            {**CONVERTED, 'ingress': {**INGRESS, 'annotations': {'other': 'y'}}},
            {**CONVERTED, 'core': {'image': {'tag': 'x'}, 'demo': {}}}])

    def test_every_variant_must_be_refused(self):
        names = [f'the converted values with {REFUSED_KEY}', 'the converted values without ingress.class',
                 f'the converted values without ingress.annotations.{upgrade.AUTH_TLS_SECRET}']
        for index, name in enumerate(names):
            with self.subTest(name):
                refusals = [None if position == index else error for position, error in enumerate(VARIANT_ERRORS)]
                self.assertEqual(self.run_main(variant_refusals=refusals), 1)
                self.assertIn(f'The chart accepted {name}', self.log)

    def test_variant_must_be_refused_without_a_change(self):
        history = [*INSTALLED, {'revision': 2, 'status': 'failed'}]
        cases = {
            'other error': ({'variant_refusals': [SCHEMA_ERROR]},
                            f'about the converted values with {REFUSED_KEY} does not'),
            'new revision': ({'history_after_variant': history}, 'changed the history of the release'),
            'changed object': ({'after_variant': [service(version='2')]}, 'changed the objects of the release'),
        }
        for name, (options, message) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.run_main(**options), 1)
                self.assertIn(message, self.log)
                self.assertEqual([command[1] for command in self.helm_commands()],
                                 ['install', 'dependency', 'upgrade', 'upgrade'])

    def test_difference_fails_before_helm_test(self):
        self.assertEqual(self.run_main(after=service(uid='uid-2')), 1)
        self.assertEqual(self.helm_commands()[-1][1], 'upgrade')
        self.assertIn('Service/core-service: uid changed', self.log)

    def test_ingress_must_survive_and_other_objects_may_go(self):
        self.assertEqual(self.run_main(before=[service(), item('Ingress', 'core')]), 1)
        self.assertEqual(self.helm_commands()[-1][1], 'upgrade')
        self.assertIn('The upgrade removed Ingress/core', self.log)
        self.assertEqual(self.run_main(before=[service(), item('Secret', 'old')]), 0)
        self.assertIn('Gone: Secret/old', self.log)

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
