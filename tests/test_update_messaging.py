"""Run the messaging upgrade script against an in-process fake of kubectl and rabbitmqctl; no cluster or broker is used."""
import contextlib
import importlib.util
import io
import json
import os
import stat
import subprocess
import tempfile
import unittest

from helm_render import ROOT

_SPEC = importlib.util.spec_from_file_location(
    'update_messaging', ROOT / 'charts' / 'messaging-rabbitmq' / 'scripts' / 'update_messaging_from_2.20.0_to_2.21.0.py')
update_messaging = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(update_messaging)

LATEST_ONLY_ARGUMENTS = {'x-max-length': 1, 'x-overflow': 'drop-head'}
WORKLOADS = {
    ('deployment', 'api-gateway-deployment'): 2,
    ('deployment', 'scheduler-service-deployment'): 1,
    ('deployment', 'provisioning-rabbitmq-deployment'): 1,
    ('deployment', 'core-deployment'): 1,
}


def binding(source, destination, routing_key):
    return {'source': source, 'vhost': '/', 'destination': destination, 'destination_type': 'queue',
            'routing_key': routing_key, 'arguments': {}}


class FakeCluster:
    """Workloads whose pods outlive a scale-down by one poll, and a RabbitMQ virtual host that Core drains."""

    def __init__(self, workloads=None, stuck=(), fail=None, fail_times=1):
        self.workloads = dict(WORKLOADS if workloads is None else workloads)
        self.terminating = set()
        self.stuck = set(stuck)
        self.fail = fail
        self.fail_times = fail_times
        self.expire_instance_queue = False
        self.publish_while_core_missing = False
        self.lost = 0
        self.policy = None
        self.exchanges = {}
        self.connections = [{'user': 'proxy', 'vhost': '/'}]
        self.broker = {'template': '100Mi', 'policy': 'OrderedReady', 'replicas': 1}
        self.claims = {'data-messaging-statefulset-0': {'size': '100Mi', 'class': 'standard'}}
        self.storage_classes = {'standard': 'true'}
        self.storage_class_readable = True
        self.message_to_core_when_held = False
        self.late_reply_queue = 'core'
        self.interrupt_after_first_scale = False
        self.now = 0
        self.default_queue_type = 'classic'
        self.queues = {}
        for name in update_messaging.QUEUES:
            arguments = dict(LATEST_ONLY_ARGUMENTS) if name in update_messaging.LATEST_ONLY else {}
            self.queues[name] = {'type': 'classic', 'arguments': arguments, 'ready': 0, 'unacked': 0}
        self.queues['core.events']['ready'] = 3
        self.queues['time-quality.config']['ready'] = 1
        for name in self.stuck:
            self.queues[name]['ready'] = 1
        self.queues['core-0'] = {'type': 'classic', 'arguments': {'x-expires': 1800000}, 'ready': 0, 'unacked': 0}
        self.bindings = [binding('ilm', name, name) for name in update_messaging.QUEUES if name != 'core']
        self.bindings += [binding('ilm-proxy', 'core', f'proxymessage.{code}') for code in ('abc123', 'def456')]
        self.bindings.append(binding('ilm-proxy', 'core-0', 'proxymessage.*.core-0'))
        self.scaled = []
        self.workload_namespace = 'ilm'
        self.service_uid = 'uid-1'
        self.policy_clearable = True
        self.lost_delete_response = None
        # Broker pods other than messaging-statefulset-0: 'joined', 'separate', or 'down' (never finished starting).
        self.other_brokers = {}
        self.expire_instance_queue_on_export = False
        self.expire_instance_queue_when_held = False
        self.interrupt_on_first_scale_up = False
        self.interrupt_after_delete = None
        self.statefulset_readable = True
        self.queue_declared_on_core_start = None
        self.core_needs_provisioning = False

    def sleep(self, seconds):
        self.now += seconds

    def clock(self):
        return self.now

    @staticmethod
    def result(code, out='', err=''):
        return subprocess.CompletedProcess([], code, out, err)

    def __call__(self, argv, input=None, capture_output=True, text=True):
        assert argv[:2] == ['kubectl', '--namespace'], argv
        namespace, argv = argv[2], argv[3:]
        broker_side = argv[0] == 'exec' or argv[1:3] in (['service', 'messaging-service-headless'],
                                                         ['statefulset', 'messaging-statefulset']) \
            or argv[1] in ('pvc', 'storageclass')
        assert namespace == ('ilm' if broker_side else self.workload_namespace), (namespace, argv)
        if argv[1:3] == ['service', 'messaging-service-headless']:
            return self.result(0, self.service_uid)
        if argv[0] == 'exec':
            assert argv[1] == '-i' and argv[3:6] == ['-c', 'rabbitmq', '--'], argv
            if argv[2] != 'messaging-statefulset-0':
                return self.other_broker(argv[2], argv[7:])
            return self.rabbitmqctl(argv[7:], input)
        if argv[1:3] == ['statefulset', 'messaging-statefulset'] or argv[:2] in (['get', 'pvc'], ['get', 'storageclass'],
                                                                              ['patch', 'pvc']):
            return self.volume(argv)
        if argv[:2] == ['get', 'pods']:
            assert argv[4:6] == ['--field-selector', 'status.phase!=Succeeded,status.phase!=Failed'], argv
            name = argv[3].removeprefix('app=')
            running = [key for key, count in self.workloads.items() if key[1] == name and count]
            if name in self.terminating:
                self.terminating.discard(name)
                running = [name]
            return self.result(0, '\n'.join(f'pod/{name}-{i}' for i, _ in enumerate(running)))
        if argv[0] == 'get':
            key = (argv[1], argv[2])
            if key not in self.workloads:
                return self.result(1, err=f'Error from server (NotFound): {argv[1]} "{argv[2]}" not found')
            if argv[4] == 'jsonpath={.spec.selector.matchLabels}':
                return self.result(0, json.dumps({'app': argv[2]}))
            return self.result(0, str(self.workloads[key]))
        if argv[0] == 'scale':
            key, count = (argv[1], argv[2]), int(argv[3].removeprefix('--replicas='))
            if self.workloads[key] and not count:
                self.terminating.add(argv[2])
            self.workloads[key] = count
            self.scaled.append((*key, count))
            new_queue = self.queue_declared_on_core_start
            if new_queue and count and key[1] in ('core', 'core-deployment'):
                # Core's init container declares the per-pod queue of the new pod, under the vhost default.
                self.queue_declared_on_core_start = None
                self.queues[new_queue] = {'type': self.default_queue_type, 'arguments': {'x-expires': 1800000},
                                          'ready': 0, 'unacked': 0}
                self.bindings.append(binding('ilm-proxy', new_queue, f'proxymessage.*.{new_queue}'))
            if self.interrupt_after_first_scale or (self.interrupt_on_first_scale_up and count):
                self.interrupt_after_first_scale = self.interrupt_on_first_scale_up = False
                raise KeyboardInterrupt
            return self.result(0)
        raise AssertionError(argv)

    def volume(self, argv):
        if argv[1:3] == ['statefulset', 'messaging-statefulset']:
            if self.broker is None:
                return self.result(1, err='Error from server (NotFound): statefulsets not found')
            if not self.statefulset_readable:
                return self.result(1, err='Error from server (Forbidden): statefulsets is forbidden')
            if argv[0] == 'delete':
                assert argv[3] == '--cascade=orphan', argv
                self.broker = None
                return self.result(0)
            if argv[4] == 'jsonpath={.spec.replicas}':
                return self.result(0, str(self.broker['replicas']))
            assert argv[4] == ('jsonpath={.spec.podManagementPolicy} '
                               '{.spec.volumeClaimTemplates[0].spec.resources.requests.storage}'), argv
            return self.result(0, f"{self.broker['policy']} {self.broker['template']}")
        if argv[1] == 'storageclass':
            if not self.storage_class_readable:
                return self.result(1, err='Error from server (Forbidden): storageclasses is forbidden')
            return self.result(0, self.storage_classes.get(argv[2], ''))
        claim = self.claims.get(argv[2])
        if claim is None:
            return self.result(1, err='Error from server (NotFound): persistentvolumeclaims not found')
        if argv[0] == 'patch':
            claim['size'] = json.loads(argv[4])['spec']['resources']['requests']['storage']
            return self.result(0)
        field = 'class' if argv[4] == 'jsonpath={.spec.storageClassName}' else 'size'
        return self.result(0, claim[field])

    def other_broker(self, pod, argv):
        assert argv == ['cluster_status', '--formatter', 'json'], argv
        status = self.other_brokers[pod]
        if status == 'down':
            return self.result(69, err='Error: unable to perform an operation on node')
        seed = 'rabbit@messaging-statefulset-0' if status == 'joined' else f'rabbit@{pod}'
        return self.result(0, json.dumps({'running_nodes': [seed, f'rabbit@{pod}']}))

    def core_running(self):
        if self.core_needs_provisioning and not self.workloads.get(('deployment', 'provisioning-rabbitmq-deployment')):
            # Core's init container waits for provisioning to declare its per-pod queue.
            return False
        return any(count for (_, name), count in self.workloads.items() if name in ('core', 'core-deployment'))

    def rabbitmqctl(self, argv, stdin):
        command = argv[0]
        if command == self.fail and self.fail_times:
            self.fail_times -= 1
            return self.result(69, err=f'{command} failed')
        if command == 'list_queues':
            assert argv[1:5] == ['-p', '/', '--formatter', 'json'], argv
            if self.core_running():
                for name, queue in self.queues.items():
                    if name in update_messaging.QUEUES and name not in self.stuck | set(update_messaging.LATEST_ONLY):
                        queue['ready'] = 0
            return self.result(0, json.dumps([
                {'name': name, 'type': q['type'], 'messages_ready': q['ready'], 'messages_unacknowledged': q['unacked']}
                for name, q in self.queues.items()]))
        if command == 'list_connections':
            connected = list(self.connections)
            if self.core_running():
                connected.append({'user': 'core', 'vhost': '/'})
            return self.result(0, json.dumps(connected))
        if command == 'list_exchanges':
            assert argv[1:] == ['-p', '/', '--formatter', 'json', 'name'], argv
            return self.result(0, json.dumps([{'name': name} for name in ('ilm', 'ilm-proxy', *self.exchanges)]))
        if command == 'list_policies':
            assert argv[1:] == ['-p', '/', '--formatter', 'json'], argv
            return self.result(0, json.dumps([{'name': self.policy}] if self.policy else []))
        if command == 'set_policy':
            assert argv[1:8] == ['-p', '/', '--apply-to', 'exchanges', '--priority', '1000', 'ilm-conversion'], argv
            assert argv[8] in ('^(ilm|ilm\\-proxy)$', '^(ilm|ilm\\-proxy|replies)$'), argv
            self.policy = json.loads(argv[9])['alternate-exchange']
            if self.message_to_core_when_held:
                # A remote proxy's reply that reaches core or a Core pod queue after the final drain check.
                self.message_to_core_when_held = False
                self.queues[self.late_reply_queue]['ready'] += 1
            if self.expire_instance_queue_when_held:
                self.expire_instance_queue_when_held = False
                self.queues.pop('core-0')
                self.bindings = [b for b in self.bindings if b['destination'] != 'core-0']
            return self.result(0)
        if command == 'clear_policy':
            if not self.policy_clearable:
                return self.result(69, err='clear_policy failed')
            self.policy = None
            return self.result(0)
        if command == 'export_definitions':
            if self.expire_instance_queue_on_export:
                self.expire_instance_queue_on_export = False
                self.queues.pop('core-0')
                self.bindings = [b for b in self.bindings if b['destination'] != 'core-0']
            return self.result(0, json.dumps({
                'vhosts': [{'name': '/', 'metadata': {'default_queue_type': self.default_queue_type}}],
                'exchanges': [{'name': name, 'vhost': '/', 'type': kind, 'durable': True, 'auto_delete': False,
                               'internal': False, 'arguments': {}}
                              for name, kind in (('ilm', 'direct'), ('ilm-proxy', 'topic'))]
                + list(self.exchanges.values()),
                'permissions': [{'user': user, 'vhost': '/', 'write': write} for user, write in
                                (('admin', '.*'), ('core', '^ilm(-proxy)?$'), ('proxy', '^ilm-proxy$'))],
                'queues': [{'name': name, 'vhost': '/', 'durable': True, 'auto_delete': False, 'type': q['type'],
                            'arguments': {**q['arguments'], 'x-queue-type': q['type']}}
                           for name, q in self.queues.items()],
                'bindings': self.bindings}))
        if command == 'delete_queue':
            name = argv[-1]
            if name == 'core-0' and self.expire_instance_queue:
                self.queues.pop(name)
            queue = self.queues.get(name)
            if queue is None:
                return self.result(70, err='Error:\nNo such queue was found')
            if '--if-empty' in argv and (queue['type'] == 'quorum' or queue['ready']):
                return self.result(69, err=f'cannot delete queue {name}')
            del self.queues[name]
            self.bindings = [b for b in self.bindings if b['destination'] != name]
            # An auto-delete exchange goes with its last binding.
            self.exchanges = {exchange: spec for exchange, spec in self.exchanges.items()
                              if not spec['auto_delete'] or any(b['source'] == exchange for b in self.bindings)}
            if name == self.interrupt_after_delete:
                self.interrupt_after_delete = None
                raise KeyboardInterrupt
            if name == self.lost_delete_response:
                self.lost_delete_response = None
                return self.result(1, err='error: lost connection to pod')
            if name == 'core' and self.publish_while_core_missing:
                if self.policy:
                    self.queues[self.policy]['ready'] += 1
                else:
                    self.lost += 1
            return self.result(0)
        if command == 'update_vhost_metadata':
            assert argv[1:3] == ['/', '--default-queue-type'] and argv[3] in ('quorum', 'classic'), argv
            self.default_queue_type = argv[3]
            return self.result(0)
        if command == 'import_definitions':
            definitions = json.loads(stdin)
            self.exchanges.update({exchange['name']: exchange for exchange in definitions.get('exchanges', [])})
            for queue in definitions.get('queues', []):
                assert queue.get('type', queue['arguments']['x-queue-type']) == queue['arguments']['x-queue-type']
                arguments = {k: v for k, v in queue['arguments'].items() if k != 'x-queue-type'}
                self.queues.setdefault(queue['name'], {'type': queue['arguments']['x-queue-type'], 'arguments': arguments,
                                                       'ready': 0, 'unacked': 0})
            for item in definitions.get('bindings', []):
                if item['destination'] not in self.queues or item['source'] not in {'ilm', 'ilm-proxy', *self.exchanges}:
                    return self.result(69, err='resources_missing')
                if item not in self.bindings:
                    self.bindings.append(item)
            return self.result(0)
        raise AssertionError(argv)


class ConvertQuorumTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='update-messaging-')
        self.addCleanup(directory.cleanup)
        cwd = os.getcwd()
        os.chdir(directory.name)
        self.addCleanup(os.chdir, cwd)

    @staticmethod
    def run_script(cluster, *argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = update_messaging.main(['--namespace', 'ilm', *argv], cluster_factory=lambda args:
                                       update_messaging.Cluster(args, run=cluster, sleep=cluster.sleep,
                                                              clock=cluster.clock))
        return code, stdout.getvalue(), stderr.getvalue()

    def assert_converted(self, cluster, bindings, workloads=WORKLOADS):
        for name, queue in cluster.queues.items():
            with self.subTest(queue=name):
                self.assertEqual(queue['type'], 'quorum')
                expected = {'x-delivery-limit': -1}
                if name in update_messaging.LATEST_ONLY:
                    expected |= LATEST_ONLY_ARGUMENTS
                if update_messaging.INSTANCE_QUEUE.match(name):
                    expected = {'x-expires': 1800000}
                self.assertEqual(queue['arguments'], expected)
        self.assertEqual(cluster.default_queue_type, 'quorum')
        self.assertIsNone(cluster.policy)
        self.assertEqual(cluster.lost, 0)
        self.assertCountEqual(cluster.bindings, bindings)
        self.assertEqual(cluster.workloads, workloads)
        self.assertFalse(os.path.exists(update_messaging.STATE_FILE))

    def test_converts_queues_and_restores_bindings(self):
        cluster = FakeCluster()
        bindings = list(cluster.bindings)
        code, out, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertEqual(set(cluster.queues), {*update_messaging.QUEUES, 'core-0'})
        self.assert_converted(cluster, bindings)
        self.assertIn('Converted 13 queues to quorum queues and restored 14 bindings', out)
        backups = [name for name in os.listdir() if name.startswith('rabbitmq-definitions-')]
        self.assertEqual(len(backups), 1)
        self.assertEqual(stat.S_IMODE(os.stat(backups[0]).st_mode), 0o600)

    def test_message_published_while_core_is_missing_is_kept(self):
        cluster = FakeCluster()
        cluster.publish_while_core_missing = True
        code, out, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertEqual(cluster.lost, 0)
        self.assertEqual(cluster.queues['ilm-conversion']['ready'], 1)
        self.assertIn("kept in queue 'ilm-conversion'", out)
        self.assertTrue(cluster.exchanges['ilm-conversion']['auto_delete'])

    def test_grows_the_volume_and_releases_the_statefulset(self):
        cluster = FakeCluster()
        code, out, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertEqual(cluster.claims['data-messaging-statefulset-0']['size'], '1Gi')
        self.assertIsNone(cluster.broker)
        self.assertIn('run helm upgrade now', out)

    def test_volume_without_expansion_keeps_its_size(self):
        cluster = FakeCluster()
        cluster.storage_classes = {}
        code, out, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertEqual(cluster.claims['data-messaging-statefulset-0']['size'], '100Mi')
        self.assertIn('does not allow volume expansion', out)
        self.assertIsNone(cluster.broker)

    def test_custom_volume_size_keeps_its_size_but_gets_the_start_order(self):
        cluster = FakeCluster()
        cluster.broker['template'] = '5Gi'
        cluster.claims['data-messaging-statefulset-0']['size'] = '5Gi'
        self.assertEqual(self.run_script(cluster)[0], 0)
        self.assertEqual(cluster.claims['data-messaging-statefulset-0']['size'], '5Gi')
        self.assertIsNone(cluster.broker)

    def test_separate_broker_replica_is_refused(self):
        cluster = FakeCluster()
        cluster.broker['replicas'] = 3
        cluster.other_brokers = {'messaging-statefulset-1': 'separate', 'messaging-statefulset-2': 'joined'}
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn("['messaging-statefulset-1'] run as brokers of their own", err)
        self.assertEqual(cluster.scaled, [])
        self.assertTrue(all(queue['type'] == 'classic' for queue in cluster.queues.values()))

    def test_replica_that_never_started_is_no_obstacle(self):
        cluster = FakeCluster()
        cluster.broker['replicas'] = 3
        cluster.other_brokers = {'messaging-statefulset-1': 'down', 'messaging-statefulset-2': 'joined'}
        self.assertEqual(self.run_script(cluster)[0], 0)

    def test_per_pod_queue_expiring_before_the_export_is_skipped(self):
        cluster = FakeCluster()
        cluster.expire_instance_queue_on_export = True
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertNotIn('core-0', cluster.queues)
        self.assertEqual(cluster.workloads, WORKLOADS)

    def test_current_statefulset_keeping_100mi_is_left_alone(self):
        cluster = FakeCluster()
        cluster.broker['policy'] = 'Parallel'
        self.assertEqual(self.run_script(cluster)[0], 0)
        self.assertEqual(cluster.broker, {'template': '100Mi', 'policy': 'Parallel', 'replicas': 1})
        self.assertEqual(cluster.claims['data-messaging-statefulset-0']['size'], '1Gi')

    def test_unreadable_statefulset_is_an_error(self):
        cluster = FakeCluster()
        cluster.statefulset_readable = False
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn('statefulsets is forbidden', err)
        self.assertEqual(cluster.scaled, [])
        self.assertTrue(all(queue['type'] == 'classic' for queue in cluster.queues.values()))

    def test_current_statefulset_is_left_alone(self):
        cluster = FakeCluster()
        cluster.broker = {'template': '1Gi', 'policy': 'Parallel', 'replicas': 1}
        self.assertEqual(self.run_script(cluster)[0], 0)
        self.assertEqual(cluster.broker, {'template': '1Gi', 'policy': 'Parallel', 'replicas': 1})

    def test_rollback_restores_what_an_earlier_run_deleted(self):
        cluster = FakeCluster()
        before = dict(cluster.queues['core-0'])
        bindings = list(cluster.bindings)
        cluster.lost_delete_response = 'core-0'
        self.assertEqual(self.run_script(cluster)[0], 1)
        self.assertNotIn('core-0', cluster.queues)
        cluster.message_to_core_when_held = True
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn('Core processes the message', err)
        self.assertEqual(cluster.queues['core-0'], before)
        self.assertCountEqual(cluster.bindings, bindings)
        self.assertEqual(cluster.default_queue_type, 'classic')
        self.assertEqual(cluster.workloads, WORKLOADS)
        self.assertFalse(os.path.exists(update_messaging.STATE_FILE))

    def test_interrupted_resume_after_a_rollback_drains_again(self):
        cluster = FakeCluster()
        cluster.core_needs_provisioning = True
        cluster.message_to_core_when_held = True
        cluster.interrupt_on_first_scale_up = True
        with self.assertRaises(KeyboardInterrupt):
            self.run_script(cluster)
        with open(update_messaging.STATE_FILE) as file:
            self.assertEqual(json.load(file)['phase'], 'pausing')
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertEqual(cluster.queues['core']['type'], 'quorum')
        self.assertEqual(cluster.workloads, WORKLOADS)

    def test_interrupted_deletion_is_still_restored_by_a_rollback(self):
        cluster = FakeCluster()
        before = dict(cluster.queues['core-0'])
        bindings = list(cluster.bindings)
        cluster.interrupt_after_delete = 'core-0'
        with self.assertRaises(KeyboardInterrupt):
            self.run_script(cluster)
        self.assertNotIn('core-0', cluster.queues)
        cluster.message_to_core_when_held = True
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn('Core processes the message', err)
        self.assertEqual(cluster.queues['core-0'], before)
        self.assertCountEqual(cluster.bindings, bindings)
        self.assertEqual(cluster.workloads, WORKLOADS)

    @staticmethod
    def with_auto_delete_source(cluster):
        # An auto-delete exchange whose only binding goes to core-0: deleting core-0 deletes the exchange too.
        cluster.exchanges['replies'] = {'name': 'replies', 'vhost': '/', 'type': 'fanout', 'durable': True,
                                        'auto_delete': True, 'internal': False, 'arguments': {}}
        cluster.bindings.append(binding('replies', 'core-0', ''))
        return cluster

    def test_conversion_restores_an_auto_delete_source_exchange(self):
        cluster = self.with_auto_delete_source(FakeCluster())
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertIn('replies', cluster.exchanges)
        self.assertIn(binding('replies', 'core-0', ''), cluster.bindings)

    def test_rollback_restores_exchanges_and_the_original_default_queue_type(self):
        cluster = self.with_auto_delete_source(FakeCluster())
        cluster.default_queue_type = 'quorum'
        bindings = list(cluster.bindings)
        cluster.message_to_core_when_held = True
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn('Core processes the message', err)
        self.assertIn('replies', cluster.exchanges)
        self.assertCountEqual(cluster.bindings, bindings)
        self.assertEqual(cluster.default_queue_type, 'quorum')

    def test_rerun_after_core_was_stopped_starts_core_to_drain(self):
        cluster = FakeCluster()
        with open(update_messaging.STATE_FILE, 'w') as file:
            json.dump({'identity': {'namespace': 'ilm', 'ilm_namespace': 'ilm', 'vhost': '/',
                                    'pod': 'messaging-statefulset-0', 'broker': 'uid-1'},
                       'phase': 'pausing', 'workloads': [[kind, name, count] for (kind, name), count
                                                         in WORKLOADS.items()]}, file)
        for key in cluster.workloads:
            cluster.workloads[key] = 0
        cluster.queue_declared_on_core_start = 'core-deployment-5d8f9c7b6-x2k4p'
        cluster.core_needs_provisioning = True
        code, out, err = self.run_script(cluster, '--drain-timeout', '30')
        self.assertEqual(code, 0, err)
        self.assertIn('Scaling deployment/core-deployment back to 1', out)
        self.assertEqual(cluster.queues['core.events']['type'], 'quorum')
        # The per-pod queue of the restarted Core pod is converted too, with its binding.
        self.assertEqual(cluster.queues['core-deployment-5d8f9c7b6-x2k4p']['type'], 'quorum')
        self.assertIn(binding('ilm-proxy', 'core-deployment-5d8f9c7b6-x2k4p',
                              'proxymessage.*.core-deployment-5d8f9c7b6-x2k4p'), cluster.bindings)
        self.assertEqual(cluster.workloads, WORKLOADS)

    def test_expired_per_pod_queue_still_allows_a_rollback(self):
        cluster = FakeCluster()
        cluster.expire_instance_queue_when_held = True
        cluster.message_to_core_when_held = True
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn('Core processes the message', err)
        self.assertEqual(cluster.queues['core']['ready'], 1)
        self.assertEqual(cluster.workloads, WORKLOADS)
        self.assertFalse(os.path.exists(update_messaging.STATE_FILE))

    def test_message_in_core_pod_queue_rolls_back(self):
        cluster = FakeCluster()
        cluster.message_to_core_when_held = True
        cluster.late_reply_queue = 'core-0'
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn('the queue core-0', err)
        self.assertEqual(cluster.queues['core-0']['ready'], 1)
        self.assertTrue(all(q['type'] == 'classic' for q in cluster.queues.values()))
        self.assertEqual(cluster.workloads, WORKLOADS)

    def test_converted_broker_still_gets_its_volume_prepared(self):
        cluster = FakeCluster()
        self.assertEqual(self.run_script(cluster)[0], 0)
        cluster.broker = {'template': '100Mi', 'policy': 'OrderedReady', 'replicas': 1}
        cluster.claims['data-messaging-statefulset-0']['size'] = '100Mi'
        code, out, _ = self.run_script(cluster)
        self.assertEqual(code, 0)
        self.assertIn('quorum queues already', out)
        self.assertIsNone(cluster.broker)

    def test_message_reaching_core_rolls_back(self):
        cluster = FakeCluster()
        before = {name: dict(queue) for name, queue in cluster.queues.items()}
        bindings = list(cluster.bindings)
        cluster.message_to_core_when_held = True
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn('Core processes the message', err)
        self.assertEqual(cluster.queues['core']['ready'], 1)
        # core-0 was deleted before core was refused; the rollback declares it again as it was, with its binding.
        self.assertEqual(cluster.queues['core-0'], before['core-0'])
        self.assertCountEqual(cluster.bindings, bindings)
        self.assertTrue(all(q['type'] == 'classic' for name, q in cluster.queues.items()))
        self.assertNotIn('ilm-conversion', cluster.queues)
        self.assertIsNone(cluster.policy)
        self.assertEqual(cluster.default_queue_type, 'classic')
        self.assertEqual(cluster.workloads, WORKLOADS)
        self.assertFalse(os.path.exists(update_messaging.STATE_FILE))
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertEqual(cluster.queues['core']['type'], 'quorum')

    def test_lost_delete_response_keeps_ilm_stopped_for_a_rerun(self):
        cluster = FakeCluster()
        cluster.lost_delete_response = 'core'
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn('ILM stays stopped', err)
        self.assertTrue(os.path.exists(update_messaging.STATE_FILE))
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertEqual(cluster.queues['core']['type'], 'quorum')
        self.assertIn(binding('ilm-proxy', 'core', 'proxymessage.abc123'), cluster.bindings)
        self.assertEqual(cluster.workloads, WORKLOADS)

    def test_policy_that_cannot_be_cleared_keeps_the_hold_queue(self):
        cluster = FakeCluster()
        cluster.policy_clearable = False
        code, out, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertIn('could not be cleared', out)
        self.assertIn('ilm-conversion', cluster.queues)

    def test_workloads_in_another_namespace(self):
        cluster = FakeCluster()
        cluster.workload_namespace = 'ilm-apps'
        code, _, err = self.run_script(cluster, '--ilm-namespace', 'ilm-apps')
        self.assertEqual(code, 0, err)
        self.assertEqual(cluster.workloads, WORKLOADS)

    def test_state_of_another_cluster_is_refused(self):
        cluster = FakeCluster(fail='import_definitions', fail_times=1)
        self.assertEqual(self.run_script(cluster)[0], 1)
        other = FakeCluster()
        other.service_uid = 'uid-2'
        code, _, err = self.run_script(other)
        self.assertEqual(code, 1)
        self.assertIn('belongs to', err)
        self.assertEqual(other.scaled, [])

    def test_converted_queues_still_set_the_vhost_default(self):
        cluster = FakeCluster()
        for queue in cluster.queues.values():
            queue['type'] = 'quorum'
        self.assertEqual(self.run_script(cluster)[0], 0)
        self.assertEqual(cluster.default_queue_type, 'quorum')

    def test_interrupted_pause_keeps_replica_counts(self):
        cluster = FakeCluster()
        cluster.interrupt_after_first_scale = True
        with self.assertRaises(KeyboardInterrupt):
            self.run_script(cluster)
        self.assertEqual(cluster.workloads[('deployment', 'api-gateway-deployment')], 0)
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertEqual(cluster.workloads, WORKLOADS)

    def test_state_of_another_namespace_is_refused(self):
        with open(update_messaging.STATE_FILE, 'w') as file:
            json.dump({'identity': {'namespace': 'other', 'vhost': '/', 'pod': 'messaging-statefulset-0'},
                       'phase': 'converting'}, file)
        cluster = FakeCluster()
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn("'namespace': 'other'", err)
        self.assertEqual(cluster.scaled, [])

    def test_unrecognized_core_queue_is_left_alone(self):
        cluster = FakeCluster()
        cluster.queues['core-reporting'] = {'type': 'classic', 'arguments': {}, 'ready': 7, 'unacked': 0}
        self.assertEqual(self.run_script(cluster)[0], 0)
        self.assertEqual(cluster.queues['core-reporting'], {'type': 'classic', 'arguments': {}, 'ready': 7,
                                                           'unacked': 0})

    def test_existing_hold_queue_is_refused(self):
        cluster = FakeCluster()
        cluster.queues['ilm-conversion'] = {'type': 'classic', 'arguments': {}, 'ready': 0, 'unacked': 0}
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn("named 'ilm-conversion' exists", err)
        self.assertEqual(cluster.scaled, [])

    def test_unreadable_storage_class_keeps_the_size(self):
        cluster = FakeCluster()
        cluster.storage_class_readable = False
        code, out, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertIn('cannot be read', out)
        self.assertEqual(cluster.claims['data-messaging-statefulset-0']['size'], '100Mi')
        self.assertIsNone(cluster.broker)

    def test_connected_publisher_converts_nothing(self):
        cluster = FakeCluster()
        cluster.connections.append({'user': 'admin', 'vhost': '/'})
        code, _, err = self.run_script(cluster, '--drain-timeout', '30')
        self.assertEqual(code, 1)
        self.assertIn("broker users ['admin']", err)
        self.assertTrue(all(queue['type'] == 'classic' for queue in cluster.queues.values()))
        self.assertEqual(cluster.workloads, WORKLOADS)

    def test_waits_for_terminating_pods(self):
        cluster = FakeCluster()
        self.assertEqual(self.run_script(cluster)[0], 0)
        self.assertGreaterEqual(cluster.now, 4 * update_messaging.POLL_SECONDS)

    def test_second_run_changes_nothing(self):
        cluster = FakeCluster()
        self.assertEqual(self.run_script(cluster)[0], 0)
        cluster.scaled.clear()
        code, out, _ = self.run_script(cluster)
        self.assertEqual(code, 0)
        self.assertIn('quorum queues already', out)
        self.assertEqual(cluster.scaled, [])

    def test_queue_that_does_not_drain_converts_nothing(self):
        cluster = FakeCluster(stuck=['core.audit-logs'])
        code, _, err = self.run_script(cluster, '--drain-timeout', '30')
        self.assertEqual(code, 1)
        self.assertIn('Nothing was converted', err)
        self.assertTrue(all(queue['type'] == 'classic' for queue in cluster.queues.values()))
        self.assertEqual(cluster.workloads, WORKLOADS)

    def test_failed_export_converts_nothing(self):
        cluster = FakeCluster(fail='export_definitions')
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn('Nothing was converted', err)
        self.assertEqual(cluster.workloads, WORKLOADS)
        self.assertFalse(os.path.exists(update_messaging.STATE_FILE))

    def test_rerun_finishes_a_failed_conversion(self):
        cluster = FakeCluster(fail='import_definitions', fail_times=2)
        bindings = list(cluster.bindings)
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn('run this script again', err)
        self.assertTrue(all(count == 0 for count in cluster.workloads.values()))
        self.assertTrue(os.path.exists(update_messaging.STATE_FILE))
        code, out, err = self.run_script(cluster)
        self.assertEqual(code, 1, out)
        code, out, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertIn('Continuing the conversion', out)
        self.assert_converted(cluster, bindings)

    def test_statefulset_core_without_provisioning(self):
        workloads = {('deployment', 'api-gateway-deployment'): 1, ('deployment', 'scheduler-service-deployment'): 1,
                     ('statefulset', 'core'): 2}
        cluster = FakeCluster(workloads)
        cluster.expire_instance_queue = True
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertEqual(cluster.queues['core-0']['type'], 'quorum')
        self.assertIn(('statefulset', 'core', 0), cluster.scaled)
        self.assertNotIn('provisioning-rabbitmq-deployment', {name for _, name, _ in cluster.scaled})
        self.assertEqual(cluster.workloads, workloads)

    def test_broker_without_discovery_work_queue(self):
        cluster = FakeCluster()
        del cluster.queues['provider.discovery-work']
        cluster.bindings = [b for b in cluster.bindings if b['destination'] != 'provider.discovery-work']
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 0, err)
        self.assertNotIn('provider.discovery-work', cluster.queues)
        self.assertTrue(all(queue['type'] == 'quorum' for queue in cluster.queues.values()))

    def test_offline_queue_changes_nothing(self):
        cluster = FakeCluster()
        cluster.queues['core.actions']['type'] = 'rabbit_classic_queue'
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn('not online', err)
        self.assertEqual(cluster.scaled, [])

    def test_wrong_virtual_host_changes_nothing(self):
        cluster = FakeCluster()
        cluster.queues = {}
        code, _, err = self.run_script(cluster)
        self.assertEqual(code, 1)
        self.assertIn('check --vhost', err)
        self.assertEqual(cluster.scaled, [])


if __name__ == '__main__':
    unittest.main()
