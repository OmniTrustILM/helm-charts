"""Render the bundled RabbitMQ definitions and check that every ILM queue is a quorum queue; no cluster access is required."""
import base64
import json
import unittest

from helm_render import object_by_name, render, synthetic_values

QUEUES = {
    'core', 'core.audit-logs', 'core.notifications', 'core.scheduler', 'core.actions', 'core.validation',
    'core.events', 'provider.status-poll', 'provider.discovery-work', 'time-quality.config',
    'time-quality.config-request', 'time-quality.results',
}
LATEST_ONLY = {'time-quality.config', 'time-quality.config-request'}


def secret_value(secret, key):
    if key in secret.get('stringData', {}):
        return secret['stringData'][key]
    return base64.b64decode(secret['data'][key]).decode()


def definitions(objects, secret):
    return json.loads(secret_value(object_by_name(objects, 'Secret', secret), 'messaging.definitions.json'))


class QuorumQueuesTest(unittest.TestCase):
    def assert_quorum(self, defs):
        self.assertEqual(defs['vhosts'], [{'name': '/', 'metadata': {'default_queue_type': 'quorum'}}])
        self.assertEqual({queue['name'] for queue in defs['queues']}, QUEUES)
        for queue in defs['queues']:
            with self.subTest(queue=queue['name']):
                self.assertEqual(queue['vhost'], '/')
                self.assertIs(queue['durable'], True)
                self.assertIs(queue['auto_delete'], False)
                expected = {'x-queue-type': 'quorum', 'x-delivery-limit': -1}
                if queue['name'] in LATEST_ONLY:
                    expected |= {'x-max-length': 1, 'x-overflow': 'drop-head'}
                self.assertEqual(queue['arguments'], expected)

    def test_umbrella_declares_quorum(self):
        objects = render('ilm', synthetic_values('ilm'))
        self.assert_quorum(definitions(objects, 'messaging-secret'))

    def test_broker_node_count_ignores_the_global_replica_count(self):
        values = synthetic_values('ilm')
        values['global']['replicaCount'] = 2
        values.setdefault('messagingService', {})['replicaCount'] = 3
        objects = render('ilm', values)
        self.assertEqual(object_by_name(objects, 'StatefulSet', 'messaging-statefulset')['spec']['replicas'], 3)
        self.assertEqual(object_by_name(objects, 'Deployment', 'core-deployment')['spec']['replicas'], 2)


if __name__ == '__main__':
    unittest.main()
