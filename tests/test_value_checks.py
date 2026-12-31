"""The checks that the ILM chart runs on the values before it renders anything else."""
import json
import unittest

import yaml

from helm_render import chart_path, render, synthetic_values
from values_converter import KEYS

SWITCHES = {  # the condition of each optional subchart that holds a value of a pair
    'provisioningRabbitMq': 'global.provisioning.rabbitMq.enabled',
    'keycloakInternal': 'global.keycloak.enabled',
}


def values_with(settings):
    """The synthetic values with a value at each dotted path."""
    values = synthetic_values('ilm')
    for path, value in settings.items():
        *parents, key = path.split('.')
        node = values
        for parent in parents:
            node = node.setdefault(parent, {})
        node[key] = value
    return values


def rendered(settings):
    # The checks are for a user who skips the schema, so the schema must not answer in their place.
    return render('ilm', values_with(settings), skip_schema=True)


class ValueChecksTest(unittest.TestCase):
    def assert_refused(self, settings, *texts):
        with self.assertRaises(AssertionError) as caught:
            rendered(settings)
        for text in texts:
            self.assertIn(text, str(caught.exception))


class OldKeysTest(ValueChecksTest):
    def test_every_moved_key_is_refused_with_its_new_place(self):
        for entry in KEYS['moved']:
            with self.subTest(key=entry['old']):
                self.assert_refused({entry['old']: {}}, f'  {entry["old"]}: moved to {entry["new"]}\n',
                                    KEYS['converter'], KEYS['note'])

    def test_every_removed_key_is_refused_with_the_reason(self):
        for entry in KEYS['removed']:
            with self.subTest(key=entry['old']):
                self.assert_refused({entry['old']: {}}, f'  {entry["old"]}: removed, {entry["reason"]}\n',
                                    KEYS['converter'], KEYS['note'])

    def test_dependency_tags_are_refused(self):
        self.assert_refused({'tags': {'opa': False}}, '  tags: removed, ')

    def test_one_message_names_all_old_keys(self):
        old_keys = [entry['old'] for entry in KEYS['moved'] + KEYS['removed']]
        self.assert_refused(dict.fromkeys(old_keys, 'x'), *(f'  {key}: ' for key in old_keys))

    def test_old_keys_are_reported_before_any_other_error(self):
        # Each of the other settings stops the render of a subchart, of Core's chart or of a later check.
        self.assert_refused({'image.tag': 'x', 'core.workloadType': 'x', 'nameOverride': 'x', 'global.hostName': '',
                             'schedulerService.existingSecret': 'scheduler-service-secret'}, 'image: moved to core.image')

    def test_checks_have_the_deepest_path_of_all_templates(self):
        """Helm renders the template with the deepest path first."""
        chart = chart_path('ilm')
        depths = {}
        for file in chart.rglob('*'):
            path = file.relative_to(chart)
            if file.is_file() and 'templates' in path.parts and not file.name.startswith('_'):
                depths.setdefault(len(path.parts), []).append(path.name)
        self.assertEqual(['validate.yaml'], depths[max(depths)])


class PairedKeysTest(ValueChecksTest):
    def assert_differ(self, settings, pair, value, copy):
        self.assert_refused(settings, f'{pair["value"]} ({json.dumps(value)}) and {pair["copy"]} ({json.dumps(copy)})')

    def test_a_value_set_on_one_side_only_is_refused(self):
        defaults = yaml.safe_load((chart_path('core') / 'values.yaml').read_text())
        for pair in KEYS['paired']:
            default = defaults
            for key in pair['copy'].split('.')[1:]:
                default = default[key]
            other = not default if isinstance(default, bool) else type(default)('1234')
            enabled = {switch: True for block, switch in SWITCHES.items() if pair['value'].startswith(f'{block}.')}
            with self.subTest(value=pair['value']):
                self.assert_differ({**enabled, pair['value']: other}, pair, other, default)
                self.assert_differ({**enabled, pair['copy']: other}, pair, default, other)

    def test_equal_values_are_accepted(self):
        rendered({'authService.service.port': 9090, 'core.platform.authService.port': 9090})

    def test_a_value_equal_to_the_default_of_the_other_side_is_accepted(self):
        for path in ('authService.service.port', 'core.platform.authService.port'):
            with self.subTest(path=path):
                rendered({path: 8080})

    def test_values_of_different_types_are_refused(self):
        security = next(pair for pair in KEYS['paired'] if pair['copy'].endswith('.securityEnabled'))
        self.assert_differ({SWITCHES['provisioningRabbitMq']: True, security['value']: False,
                            security['copy']: 'false'}, security, False, 'false')
        port = next(pair for pair in KEYS['paired'] if pair['value'] == 'authService.service.port')
        self.assert_differ({port['value']: 9090, port['copy']: '9090'}, port, 9090, '9090')

    def test_values_of_a_disabled_subchart_are_not_compared(self):
        for block, switch in SWITCHES.items():
            pairs = [pair for pair in KEYS['paired'] if pair['value'].startswith(f'{block}.')]
            self.assertTrue(pairs)
            for pair in pairs:
                for side in ('value', 'copy'):
                    with self.subTest(path=pair[side]):
                        rendered({switch: False, pair[side]: 1234})


class PlatformChecksTest(ValueChecksTest):
    def test_provisioning_needs_rabbitmq(self):
        self.assert_refused({'global.provisioning.rabbitMq.enabled': True, 'messagingService.enabled': False,
                             'global.messaging.external': {'enabled': True, 'brokerType': 'servicebus',
                                                           'host': 'ns.servicebus.windows.net', 'amqp': {'port': 5671}}},
                            'global.provisioning.rabbitMq.enabled (true)',
                            'global.messaging.external.brokerType is servicebus')

    def test_queue_exchange_has_to_be_the_one_of_the_provisioning_service(self):
        settings = {'global.provisioning.rabbitMq.enabled': True, 'global.proxy.enabled': True}
        rendered(settings)
        other = {'global.provisioning.queue.exchange': 'other'}
        self.assert_refused({**settings, **other}, 'global.provisioning.queue.exchange ("other")',
                            'provisioningRabbitMq.bootstrap.proxy.exchange ("ilm-proxy")')
        rendered({**settings, **other, 'provisioningRabbitMq.bootstrap.proxy.exchange': 'other'})
        rendered({**settings, **other, 'global.provisioning.apiUrl': 'https://provisioning.example.invalid'})

    def test_keycloak_needs_the_global_host_name(self):
        settings = {'global.keycloak.enabled': True, 'global.hostName': '', 'hostName': 'ilm.example.invalid'}
        self.assert_refused(settings, 'global.keycloak.enabled (true)', 'global.hostName')
        rendered({**settings, 'global.keycloak.enabled': False})

    def test_provisioning_switch_must_not_be_null(self):
        # Helm installs a dependency whose condition is null, so null would turn the service on.
        for path in ('global.provisioning', 'global.provisioning.rabbitMq', 'global.provisioning.rabbitMq.enabled'):
            with self.subTest(path=path):
                self.assert_refused({path: None}, 'global.provisioning.rabbitMq.enabled must be true or false')

    def test_global_replica_count_must_not_be_null(self):
        # Without the global key each chart takes its own default, not the count that the values set beside it.
        self.assert_refused({'global.replicaCount': None, 'core.replicaCount': 0},
                            'global.replicaCount must not be null', 'set it to ""')

    def test_messages_of_core_name_the_key_of_this_chart(self):
        self.assert_refused({'core.workloadType': 'DaemonSet'}, 'core.workloadType must be')

    def test_removed_connector_must_not_be_enabled(self):
        self.assert_refused({'ejbcaNgConnector.enabled': True}, 'ejbcaNgConnector.enabled is true',
                            'set ejbcaNgConnector.enabled to false')


if __name__ == '__main__':
    unittest.main()
