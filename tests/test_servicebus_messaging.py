"""An external Azure Service Bus broker, with SAS credentials or with Entra ID."""
import unittest

from helm_render import object_by_name, render, synthetic_values

HOST = 'ns.servicebus.windows.net'
URL = f'amqps://{HOST}:5671'
CREDENTIAL_ENV = ('BROKER_USERNAME', 'BROKER_PASSWORD')
SERVICE_BUS_ENV = ('BROKER_TYPE', 'BROKER_URL')
CREDENTIAL_KEYS = ('messaging.username', 'messaging.password', 'messaging.core.username', 'messaging.core.password')


def env_by_name(container):
    names = [entry['name'] for entry in container.get('env', [])]
    duplicates = {n for n in names if names.count(n) > 1}
    if duplicates:
        raise AssertionError(f"{container['name']} renders {sorted(duplicates)} more than once")
    return {entry['name']: entry for entry in container.get('env', [])}


def container_env(objects, name):
    workload = object_by_name(objects, 'Deployment', name + '-deployment')
    return env_by_name(next(c for c in workload['spec']['template']['spec']['containers'] if c['name'] == name))


def monitor_container(objects):
    workload = object_by_name(objects, 'Deployment', 'core-deployment')
    return next(c for c in workload['spec']['template']['spec']['containers'] if c['name'] == 'time-quality-monitor')


def monitor_env(objects):
    return env_by_name(monitor_container(objects))


MONITOR_KEYS = ('messaging.time-quality-monitor.username', 'messaging.time-quality-monitor.password')
WORKLOAD_IDENTITY = {'name': 'BROKER_AZURE_CREDENTIAL_TYPE', 'value': 'workload-identity'}


def entra_monitor_values(**additional_env):
    values = entra_values()
    values['timeQualityMonitor'] = {'enabled': True,
                                    'additionalEnv': additional_env or {'variables': [WORKLOAD_IDENTITY]}}
    return values


def external_values(**external):
    values = synthetic_values('ilm')
    values['messagingService']['enabled'] = False
    values['global']['messaging']['external'] = {'enabled': True, 'host': HOST, 'amqp': {'port': '5671'},
                                                 **external}
    return values


def entra_values():
    values = external_values(brokerType='servicebus', authentication='entraId')
    for key in ('username', 'password', 'coreUsername', 'corePassword'):
        del values['global']['messaging'][key]
    return values


class ServiceBusMessaging(unittest.TestCase):
    def assert_service_bus_env(self, env, url=URL):
        self.assertEqual(env['BROKER_TYPE'], {'name': 'BROKER_TYPE', 'value': 'SERVICEBUS'})
        self.assertEqual(env['BROKER_URL'], {'name': 'BROKER_URL', 'value': url})

    def test_external_rabbitmq_renders_no_service_bus_env(self):
        objects = render('ilm', external_values())
        for deployment in ('core', 'scheduler-service'):
            env = container_env(objects, deployment)
            for name in SERVICE_BUS_ENV:
                self.assertNotIn(name, env, deployment)
            for name in CREDENTIAL_ENV:
                self.assertIn('secretKeyRef', env[name]['valueFrom'], deployment)

    def test_service_bus_renders_type_and_url_with_sas_credentials(self):
        objects = render('ilm', external_values(brokerType='servicebus'))
        for deployment in ('core', 'scheduler-service'):
            env = container_env(objects, deployment)
            self.assert_service_bus_env(env)
            for name in CREDENTIAL_ENV:
                self.assertIn('secretKeyRef', env[name]['valueFrom'], deployment)

    def test_service_bus_with_sas_still_requires_core_credentials(self):
        values = external_values(brokerType='servicebus')
        del values['global']['messaging']['coreUsername']
        with self.assertRaisesRegex(AssertionError, 'coreUsername is required'):
            render('ilm', values)

    def test_entra_id_renders_without_broker_credentials(self):
        objects = render('ilm', entra_values())
        for deployment in ('core', 'scheduler-service'):
            env = container_env(objects, deployment)
            self.assert_service_bus_env(env)
            for name in CREDENTIAL_ENV:
                self.assertNotIn(name, env, deployment)
        secret = object_by_name(objects, 'Secret', 'messaging-secret')
        for key in CREDENTIAL_KEYS:
            self.assertNotIn(key, secret.get('stringData') or {}, key)

    def test_entra_id_ignores_credentials_that_are_set(self):
        values = external_values(brokerType='servicebus', authentication='entraId')
        objects = render('ilm', values)
        for deployment in ('core', 'scheduler-service'):
            env = container_env(objects, deployment)
            for name in CREDENTIAL_ENV:
                self.assertNotIn(name, env, deployment)

    def test_entra_id_with_existing_secret_reads_no_broker_credentials(self):
        values = entra_values()
        values['global']['messaging']['existingSecret'] = 'external-messaging'
        objects = render('ilm', values)
        for deployment in ('core', 'scheduler-service'):
            env = container_env(objects, deployment)
            for name in CREDENTIAL_ENV:
                self.assertNotIn(name, env, deployment)

    def test_entra_id_requires_service_bus(self):
        values = entra_values()
        del values['global']['messaging']['external']['brokerType']
        with self.assertRaisesRegex(AssertionError, 'entraId requires .*brokerType: servicebus'):
            render('ilm', values)

    def test_unknown_broker_type_and_authentication_fail(self):
        for key, value in (('brokerType', 'kafka'), ('authentication', 'oauth')):
            for enabled in (True, False):
                with self.subTest(key=key, enabled=enabled):
                    values = external_values(**{key: value})
                    values['global']['messaging']['external']['enabled'] = enabled
                    values['messagingService']['enabled'] = not enabled
                    with self.assertRaisesRegex(AssertionError, f'{key}.* must be'):
                        render('ilm', values)

    def test_service_bus_requires_host_and_port(self):
        values = external_values(brokerType='servicebus')
        values['global']['messaging']['external']['amqp']['port'] = ''
        with self.assertRaisesRegex(AssertionError, 'amqp.port'):
            render('ilm', values)

    def test_additional_env_wins_over_rendered_type_and_url(self):
        # A deployment may already set both through global.additionalEnv, e.g. with a failover URL.
        custom = 'failover:(amqps://custom.servicebus.windows.net:5671)?failover.maxReconnectAttempts=5'
        values = external_values(brokerType='servicebus')
        values['global']['additionalEnv'] = {'variables': [{'name': 'BROKER_TYPE', 'value': 'SERVICEBUS'},
                                                           {'name': 'BROKER_URL', 'value': custom}]}
        objects = render('ilm', values)
        for deployment in ('core', 'scheduler-service'):
            self.assert_service_bus_env(container_env(objects, deployment), url=custom)

    def test_core_additional_env_wins_over_rendered_url(self):
        values = external_values(brokerType='servicebus')
        values['additionalEnv'] = {'variables': [{'name': 'BROKER_URL', 'value': 'amqps://other:5671'}]}
        objects = render('ilm', values)
        self.assert_service_bus_env(container_env(objects, 'core'), url='amqps://other:5671')
        self.assert_service_bus_env(container_env(objects, 'scheduler-service'))

    def test_global_and_component_additional_env_render_together(self):
        # The documented Entra ID layout: a shared failover URL plus each component's own identity.
        custom = 'failover:(amqps://ns.servicebus.windows.net:5671)?failover.maxReconnectAttempts=20'
        values = entra_values()
        values['global']['additionalEnv'] = {'variables': [{'name': 'BROKER_URL', 'value': custom}]}
        values['additionalEnv'] = {'variables': [{'name': 'BROKER_AZURE_CLIENT_ID', 'value': 'core'}]}
        values['schedulerService'] = {'additionalEnv': {'variables': [{'name': 'BROKER_AZURE_CLIENT_ID',
                                                                       'value': 'scheduler'}]}}
        objects = render('ilm', values)
        for deployment in ('core', 'scheduler-service'):
            env = container_env(objects, deployment)
            self.assert_service_bus_env(env, url=custom)
            self.assertEqual(env['BROKER_AZURE_CLIENT_ID']['value'], deployment.split('-')[0])

    def test_service_bus_reaches_the_time_quality_monitor(self):
        # A failover URL is for Core's Java client; the monitor's client takes the plain one.
        sas = external_values(brokerType='servicebus')
        sas['timeQualityMonitor'] = {'enabled': True}
        for values in (sas, entra_monitor_values()):
            values['global']['additionalEnv'] = {'variables': [
                {'name': 'BROKER_URL', 'value': 'failover:(amqps://other:5671)'},
                {'name': 'OTEL_SDK_DISABLED', 'value': 'true'}]}
            values['additionalEnv'] = {'variables': [{'name': 'BROKER_AZURE_TENANT_ID', 'value': 'core'}]}
            env = monitor_env(render('ilm', values))
            self.assert_service_bus_env(env)
            self.assertNotIn('OTEL_SDK_DISABLED', env, 'global.additionalEnv does not reach the sidecar')
            self.assertNotIn('BROKER_AZURE_TENANT_ID', env, 'Core additionalEnv does not reach the sidecar')

    def test_time_quality_monitor_keeps_its_credentials_with_sas(self):
        values = external_values(brokerType='servicebus')
        values['timeQualityMonitor'] = {'enabled': True}
        objects = render('ilm', values)
        self.assertEqual(monitor_env(objects)['BROKER_USERNAME']['valueFrom']['secretKeyRef']['key'], MONITOR_KEYS[0])
        secret = object_by_name(objects, 'Secret', 'messaging-secret')
        for key in MONITOR_KEYS:
            self.assertIn(key, secret['stringData'])

    def test_entra_id_time_quality_monitor_uses_its_own_settings(self):
        for credentials_set in (False, True):
            values = entra_monitor_values()
            if not credentials_set:
                for key in ('timeQualityMonitorUsername', 'timeQualityMonitorPassword'):
                    del values['global']['messaging'][key]
            objects = render('ilm', values)
            env = monitor_env(objects)
            for name in CREDENTIAL_ENV:
                self.assertNotIn(name, env, f'credentials set: {credentials_set}')
            self.assertEqual(env['BROKER_AZURE_CREDENTIAL_TYPE'], WORKLOAD_IDENTITY)
            self.assert_service_bus_env(env)
            secret = object_by_name(objects, 'Secret', 'messaging-secret')
            for key in MONITOR_KEYS:
                self.assertNotIn(key, secret.get('stringData') or {}, f'credentials set: {credentials_set}')

    def test_entra_id_time_quality_monitor_with_existing_secret_reads_no_credentials(self):
        values = entra_monitor_values()
        values['global']['messaging']['existingSecret'] = 'external-messaging'
        env = monitor_env(render('ilm', values))
        for name in CREDENTIAL_ENV:
            self.assertNotIn(name, env)

    def test_entra_id_time_quality_monitor_requires_its_own_settings(self):
        values = entra_values()
        values['timeQualityMonitor'] = {'enabled': True}
        with self.assertRaisesRegex(AssertionError, 'timeQualityMonitor.additionalEnv must give the time-quality monitor'):
            render('ilm', values)
        container = monitor_container(render('ilm', entra_monitor_values(secrets=['monitor-entra-id'])))
        self.assertEqual(container['envFrom'], [{'secretRef': {'name': 'monitor-entra-id'}}])

    def test_time_quality_monitor_additional_env_wins_once(self):
        values = external_values(brokerType='servicebus')
        values['timeQualityMonitor'] = {'enabled': True, 'additionalEnv': {
            'variables': [{'name': '{{ printf "BROKER_%s" "URL" }}', 'value': 'amqps://other:5671'},
                          {'name': 'LOG_LEVEL', 'value': 'DEBUG'}],
            'configMaps': ['monitor-settings'], 'secrets': ['monitor-secrets']}}
        objects = render('ilm', values)
        env = monitor_env(objects)
        self.assertEqual(env['BROKER_URL']['value'], 'amqps://other:5671')
        self.assertEqual(env['LOG_LEVEL']['value'], 'DEBUG')
        self.assertEqual(monitor_container(objects)['envFrom'], [{'configMapRef': {'name': 'monitor-settings'}},
                                                                 {'secretRef': {'name': 'monitor-secrets'}}])

    def test_time_quality_monitor_additional_env_can_replace_every_variable(self):
        values = external_values(brokerType='servicebus')
        names = ('LISTEN_PORT', 'LOG_LEVEL', 'BROKER_HOST', 'BROKER_PORT', 'BROKER_USERNAME', 'BROKER_PASSWORD',
                 'BROKER_VIRTUAL_HOST', 'BROKER_TYPE', 'BROKER_URL')
        values['timeQualityMonitor'] = {'enabled': True, 'additionalEnv': {
            'variables': [{'name': name, 'value': 'custom'} for name in names]}}
        env = monitor_env(render('ilm', values))
        self.assertEqual(sorted(env), sorted(names))
        self.assertTrue(all(entry['value'] == 'custom' for entry in env.values()))

    def test_rabbitmq_leaves_the_time_quality_monitor_unchanged(self):
        values = external_values()
        values['timeQualityMonitor'] = {'enabled': True}
        env = monitor_env(render('ilm', values))
        for name in SERVICE_BUS_ENV:
            self.assertNotIn(name, env)

    def test_additional_env_name_is_compared_as_rendered(self):
        values = external_values(brokerType='servicebus')
        values['global']['additionalEnv'] = {'variables': [
            {'name': '{{ printf "BROKER_%s" "URL" }}', 'value': 'amqps://other:5671'}]}
        objects = render('ilm', values)
        for deployment in ('core', 'scheduler-service'):
            self.assert_service_bus_env(container_env(objects, deployment), url='amqps://other:5671')

    def test_bundled_provisioning_requires_rabbitmq(self):
        values = external_values(brokerType='servicebus')
        values['provisioningRabbitMq'] = {'enabled': True}
        with self.assertRaisesRegex(AssertionError, 'provisioningRabbitMq'):
            render('ilm', values)

    def test_service_bus_settings_require_external_messaging(self):
        for external in ({'brokerType': 'servicebus'}, {'authentication': 'entraId'}):
            with self.subTest(external=external):
                values = synthetic_values('ilm')
                values['global']['messaging']['external'] = external
                with self.assertRaisesRegex(AssertionError, 'requires global.messaging.external.enabled: true'):
                    render('ilm', values)

    def test_rabbitmq_settings_are_accepted_without_external_messaging(self):
        values = synthetic_values('ilm')
        values['global']['messaging']['external'] = {'brokerType': 'rabbitmq', 'authentication': 'credentials'}
        objects = render('ilm', values)
        for deployment in ('core', 'scheduler-service'):
            env = container_env(objects, deployment)
            for name in CREDENTIAL_ENV:
                self.assertIn(name, env, deployment)
            for name in SERVICE_BUS_ENV:
                self.assertNotIn(name, env, deployment)

    def test_umbrella_rejects_core_local_service_bus_settings(self):
        # The scheduler subchart sees only global values, so a Core-only setting would split the two.
        for key, value in (('brokerType', 'servicebus'), ('authentication', 'entraId')):
            with self.subTest(key=key):
                values = external_values()
                values['messaging'] = {'external': {key: value}}
                with self.assertRaisesRegex(AssertionError, f'instead of messaging.external.{key}'):
                    render('ilm', values)

    def test_umbrella_reads_the_service_bus_endpoint_from_global_only(self):
        # Core's own host would reach Core only; the scheduler reads the global one first.
        for key in ('host', 'port'):
            with self.subTest(key=key):
                values = external_values(brokerType='servicebus')
                values['messaging'] = {'external': {'host': HOST, 'amqp': {'port': '5671'}}}
                # The scheduler gets its own endpoint so that only Core's check can fail.
                values['schedulerService'] = {'messaging': {'external': {'host': 'other.servicebus.windows.net',
                                                                         'amqp': {'port': 5671}}}}
                if key == 'host':
                    values['global']['messaging']['external']['host'] = ''
                else:
                    values['global']['messaging']['external']['amqp']['port'] = ''
                with self.assertRaisesRegex(AssertionError, 'global.messaging.external.host and'):
                    render('ilm', values)

    def test_umbrella_rejects_scheduler_local_service_bus_settings(self):
        # Core reads only the global values, so a scheduler-only setting would split the two.
        for key, value in (('brokerType', 'servicebus'), ('authentication', 'entraId')):
            with self.subTest(key=key):
                values = external_values(brokerType='servicebus')
                values['schedulerService'] = {'messaging': {'external': {key: value}}}
                with self.assertRaisesRegex(AssertionError, f'global.messaging.external.{key}'):
                    render('ilm', values)

    def test_service_bus_requires_the_global_external_switch(self):
        # Core and the scheduler each see only the global switch besides their own, so a local one would split the two.
        local = {'external': {'enabled': True, 'host': HOST, 'amqp': {'port': '5671'}}}
        for component in ('core', 'scheduler'):
            with self.subTest(component=component):
                values = external_values(brokerType='servicebus', authentication='entraId')
                values['global']['messaging']['external']['enabled'] = False
                if component == 'core':
                    values['messaging'] = local
                else:
                    values['schedulerService'] = {'messaging': local}
                with self.assertRaisesRegex(AssertionError, 'requires global.messaging.external.enabled: true'):
                    render('ilm', values)

    def test_standalone_scheduler_with_entra_id(self):
        values = synthetic_values('scheduler-service')
        values['messaging'] = {'external': {'enabled': True, 'host': HOST, 'amqp': {'port': 5671},
                                            'brokerType': 'servicebus', 'authentication': 'entraId'}}
        env = container_env(render('scheduler-service', values), 'scheduler-service')
        self.assert_service_bus_env(env)
        for name in CREDENTIAL_ENV:
            self.assertNotIn(name, env)

    def test_standalone_scheduler_validates_without_external_messaging(self):
        for external, message in (({'brokerType': 'kafka'}, 'brokerType .*must be'),
                                  ({'authentication': 'entraId'}, 'requires global.messaging.external.enabled: true')):
            with self.subTest(external=external):
                values = synthetic_values('scheduler-service')
                values['messaging'] = {'external': external}
                with self.assertRaisesRegex(AssertionError, message):
                    render('scheduler-service', values)

    def test_standalone_scheduler_additional_env_wins(self):
        values = synthetic_values('scheduler-service')
        values['messaging'] = {'external': {'enabled': True, 'host': HOST, 'amqp': {'port': 5671},
                                            'brokerType': 'servicebus'}}
        values['additionalEnv'] = {'variables': [{'name': 'BROKER_URL', 'value': 'amqps://other:5671'}]}
        env = container_env(render('scheduler-service', values), 'scheduler-service')
        self.assert_service_bus_env(env, url='amqps://other:5671')
        for name in CREDENTIAL_ENV:
            self.assertIn(name, env)


if __name__ == '__main__':
    unittest.main()
