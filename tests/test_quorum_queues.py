"""Render the bundled RabbitMQ definitions and check that every ILM queue is a quorum queue; no cluster access is required."""
import base64
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import unittest

from helm_render import object_by_name, render, synthetic_values

QUEUES = {
    'core', 'core.audit-logs', 'core.notifications', 'core.scheduler', 'core.actions', 'core.validation',
    'core.events', 'provider.status-poll', 'provider.discovery-work', 'time-quality.config',
    'time-quality.config-request', 'time-quality.results',
}
LATEST_ONLY = {'time-quality.config', 'time-quality.config-request'}
QUORUM_CONFIG = (
    'quorum_queue.continuous_membership_reconciliation.enabled = true',
    'quorum_queue.continuous_membership_reconciliation.target_group_size = 3',
    'quorum_queue.wal_max_size_bytes = 33554432',
)


def secret_value(secret, key):
    if key in secret.get('stringData', {}):
        return secret['stringData'][key]
    return base64.b64decode(secret['data'][key]).decode()


def definitions(objects, secret):
    return json.loads(secret_value(object_by_name(objects, 'Secret', secret), 'messaging.definitions.json'))


class QuorumQueuesTest(unittest.TestCase):
    def assert_quorum(self, defs, vhost='/'):
        self.assertEqual(defs['vhosts'], [{'name': vhost, 'metadata': {'default_queue_type': 'quorum'}}])
        self.assertEqual({queue['name'] for queue in defs['queues']}, QUEUES)
        for queue in defs['queues']:
            with self.subTest(queue=queue['name']):
                self.assertEqual(queue['vhost'], vhost)
                self.assertIs(queue['durable'], True)
                self.assertIs(queue['auto_delete'], False)
                expected = {'x-queue-type': 'quorum', 'x-delivery-limit': -1}
                if queue['name'] in LATEST_ONLY:
                    expected |= {'x-max-length': 1, 'x-overflow': 'drop-head'}
                self.assertEqual(queue['arguments'], expected)

    def test_standalone_chart_declares_quorum(self):
        objects = render('messaging-rabbitmq', synthetic_values('messaging-rabbitmq'))
        self.assert_quorum(definitions(objects, 'messaging-secret-messaging-rabbitmq'))

    def test_umbrella_declares_quorum(self):
        objects = render('ilm', synthetic_values('ilm'))
        self.assert_quorum(definitions(objects, 'messaging-secret'))

    def test_custom_virtual_host(self):
        values = synthetic_values('messaging-rabbitmq')
        values['messaging']['virtualHost'] = 'ilm'
        objects = render('messaging-rabbitmq', values)
        self.assert_quorum(definitions(objects, 'messaging-secret-messaging-rabbitmq'), vhost='ilm')

    def test_quorum_broker_config(self):
        objects = render('messaging-rabbitmq', synthetic_values('messaging-rabbitmq'))
        conf = object_by_name(objects, 'ConfigMap', 'messaging-configmap-messaging-rabbitmq')['data']['messaging.rabbitmq.conf']
        for line in QUORUM_CONFIG:
            self.assertIn(line, conf.splitlines())
        self.assertNotIn('auto_remove', conf)

    def test_nodes_cluster_with_short_names(self):
        objects = render('messaging-rabbitmq', synthetic_values('messaging-rabbitmq'))
        statefulset = object_by_name(objects, 'StatefulSet', 'messaging-statefulset')['spec']
        pod = statefulset['template']['spec']
        env = {item['name']: item.get('value') for item in pod['containers'][0]['env']}
        self.assertEqual(statefulset['podManagementPolicy'], 'Parallel')
        self.assertEqual(env['RABBITMQ_NODENAME'], 'rabbit@$(MY_POD_NAME)')
        self.assertNotIn('RABBITMQ_NODE_NAME', env)
        self.assertNotIn('RABBITMQ_USE_LONGNAME', env)
        self.assertEqual(pod['dnsConfig']['searches'],
                         ['messaging-service-headless.czertainly-develop.svc.cluster.local'])
        headless = object_by_name(objects, 'Service', 'messaging-service-headless')['spec']
        self.assertIs(headless['publishNotReadyAddresses'], True)

    def test_post_start_hook_returns_while_the_broker_starts(self):
        """Kubernetes publishes the pod's address, which the other nodes need, only after the hook closes its output."""
        objects = render('messaging-rabbitmq', synthetic_values('messaging-rabbitmq'))
        pod = object_by_name(objects, 'StatefulSet', 'messaging-statefulset')['spec']['template']['spec']
        command = pod['containers'][0]['lifecycle']['postStart']['exec']['command']
        with tempfile.TemporaryDirectory() as directory:
            rabbitmqctl = Path(directory, 'rabbitmqctl')
            rabbitmqctl.write_text('#!/bin/sh\nsleep 60\n')
            rabbitmqctl.chmod(0o755)
            with subprocess.Popen(command, env={'PATH': f'{directory}:{os.environ["PATH"]}'}, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, start_new_session=True) as hook:
                try:
                    hook.communicate(timeout=10)
                finally:
                    os.killpg(hook.pid, signal.SIGKILL)
            self.assertEqual(hook.returncode, 0)

    def test_volume_defaults_to_one_gibibyte(self):
        objects = render('messaging-rabbitmq', synthetic_values('messaging-rabbitmq'))
        template = object_by_name(objects, 'StatefulSet', 'messaging-statefulset')['spec']['volumeClaimTemplates'][0]
        self.assertEqual(template['spec']['resources']['requests']['storage'], '1Gi')

    def test_broker_node_count_ignores_the_global_replica_count(self):
        values = synthetic_values('ilm')
        values['global']['replicaCount'] = 2
        values.setdefault('messagingService', {})['replicaCount'] = 3
        objects = render('ilm', values)
        self.assertEqual(object_by_name(objects, 'StatefulSet', 'messaging-statefulset')['spec']['replicas'], 3)
        self.assertEqual(object_by_name(objects, 'Deployment', 'core-deployment')['spec']['replicas'], 2)

    def test_rolling_update_waits_for_each_node(self):
        objects = render('messaging-rabbitmq', synthetic_values('messaging-rabbitmq'))
        pod = object_by_name(objects, 'StatefulSet', 'messaging-statefulset')['spec']['template']['spec']
        container = pod['containers'][0]
        self.assertEqual(container['readinessProbe']['tcpSocket'], {'port': 'amqp'})
        self.assertEqual(container['lifecycle']['preStop']['exec']['command'],
                         ['rabbitmq-upgrade', 'await_online_quorum_plus_one', '-t', '540'])
        self.assertEqual(pod['terminationGracePeriodSeconds'], 600)



if __name__ == '__main__':
    unittest.main()
