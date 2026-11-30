#!/usr/bin/python3

# This script prepares the chart's RabbitMQ broker for the upgrade of ILM from 2.20.0 (or 2.19.0) to 2.21.0. Run it
# before helm upgrade. Since 2.21.0, ILM's queues are quorum queues and the broker volume defaults to 1Gi.
#
# RabbitMQ cannot change a queue's type in place and skips queues that already exist when it loads new definitions,
# so the script converts the classic queues itself. It loses no message:
#
#   1. It scales the API gateway and the scheduler to zero, waits until Core has emptied the queues, then stops
#      provisioning and Core, and waits until no client that may publish to the ilm exchange is connected.
#   2. It saves the broker's definitions to a local backup file, and what the conversion needs to a state file.
#   3. While it works, the ilm and ilm-proxy exchanges hand what they cannot route, such as a reply from a remote
#      proxy, to the queue ilm-conversion instead of dropping it.
#   4. It deletes the empty classic queues, ILM's and Core's per-pod queues, makes quorum the virtual host's default
#      queue type, and declares them again as quorum queues. ILM's queues get no delivery limit, so that a message
#      that keeps failing is never dropped; Core's per-pod queues keep the arguments Core declares them with.
#   5. It restores every binding to the converted queues, the proxy bindings of the core queue among them, and scales
#      the components back to their previous replica counts. The queue ilm-conversion is deleted when it is empty
#      and kept otherwise.
#
# Since 2.21.0, the broker nodes start in parallel, so that they can form a cluster again after a full restart, and
# the volume template is 1Gi. A StatefulSet cannot change either, so helm upgrade fails on the old StatefulSet. The
# script grows 100Mi broker volumes to 1Gi where their StorageClass allows expansion, and deletes the StatefulSet
# without its pods; helm upgrade creates it again. Run helm upgrade right after the script.
#
# When a queue does not empty within --drain-timeout, any step before the first deletion fails, or a message reaches
# the core queue after the last check, the script resumes the components and changes nothing; run it again. When a
# later step fails, or the script is interrupted, the components stay stopped; fix the cause and run the script again
# in the same directory: it continues from the state file, which records the original replica counts before the first
# scale-down. Queues that are already quorum queues are left alone.
#
# The script needs kubectl access to the release namespace and was tested on RabbitMQ 4.2.0.

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

QUEUES = (
    'core', 'core.audit-logs', 'core.notifications', 'core.scheduler', 'core.actions', 'core.validation',
    'core.events', 'provider.status-poll', 'provider.discovery-work', 'time-quality.config',
    'time-quality.config-request', 'time-quality.results',
)
# Core republishes its configuration to these at start, so their last message is not drained.
LATEST_ONLY = ('time-quality.config', 'time-quality.config-request')
PRODUCERS = (
    ('deployment', 'api-gateway-deployment'),
    ('deployment', 'scheduler-service-deployment'),
    ('deployment', 'provisioning-rabbitmq-deployment'),
)
PROVISIONING = 'provisioning-rabbitmq-deployment'
CORE = (('deployment', 'core-deployment'), ('statefulset', 'core'))
STATE_FILE = 'update-messaging-state.json'
HOLD = 'ilm-conversion'
BROKER = 'messaging-statefulset'
HEADLESS_SERVICE = 'messaging-service-headless'
OLD_VOLUME_SIZE = '100Mi'
NEW_VOLUME_SIZE = '1Gi'
POD_MANAGEMENT_POLICY = 'Parallel'
# Core's per-pod queues are named after its pods: core-<ordinal> for a StatefulSet, core-deployment-<hash>-<id> else.
INSTANCE_QUEUE = re.compile(r'^core-([0-9]+|deployment-[a-z0-9]+-[a-z0-9]+)$')
POLL_SECONDS = 5
# Message counts of a quorum queue are refreshed every five seconds; wait for two refreshes before trusting a zero.
STATISTICS_SECONDS = 12


class ConversionError(Exception):
    pass


class RolledBack(ConversionError):
    def __init__(self, message, deleted):
        super().__init__(message)
        self.deleted = deleted


class Cluster:
    def __init__(self, args, run=subprocess.run, sleep=time.sleep, clock=time.monotonic):
        self.args = args
        self.run = run
        self.sleep = sleep
        self.clock = clock

    def kubectl(self, *argv, stdin=None, check=True, namespace=None):
        result = self.run([self.args.kubectl, '--namespace', namespace or self.args.namespace, *argv], input=stdin,
                          capture_output=True, text=True)
        if check and result.returncode:
            raise ConversionError(f"kubectl {' '.join(argv[:3])} failed: {result.stderr.strip()}")
        return result

    def rabbitmqctl(self, *argv, stdin=None, check=True, pod=None):
        return self.kubectl('exec', '-i', pod or self.args.pod, '-c', 'rabbitmq', '--', 'rabbitmqctl', *argv,
                            stdin=stdin, check=check)

    def queues(self):
        out = self.rabbitmqctl('list_queues', '-p', self.args.vhost, '--formatter', 'json',
                               'name', 'type', 'messages_ready', 'messages_unacknowledged').stdout
        return {queue['name']: queue for queue in json.loads(out)}

    def definitions(self):
        return json.loads(self.rabbitmqctl('export_definitions', '-').stdout)

    def replicas(self, kind, name, namespace=None):
        result = self.kubectl('get', kind, name, '-o', 'jsonpath={.spec.replicas}', check=False, namespace=namespace)
        if result.returncode:
            if 'NotFound' in result.stderr:
                return None
            raise ConversionError(f'kubectl get {kind} {name} failed: {result.stderr.strip()}')
        return int(result.stdout or 0)

    def scale(self, kind, name, count):
        self.kubectl('scale', kind, name, f'--replicas={count}', namespace=self.args.ilm_namespace)

    def pods(self, kind, name):
        namespace = self.args.ilm_namespace
        labels = json.loads(self.kubectl('get', kind, name, '-o', 'jsonpath={.spec.selector.matchLabels}',
                                         namespace=namespace).stdout)
        selector = ','.join(f'{key}={value}' for key, value in sorted(labels.items()))
        # A finished pod, such as a helm test, carries the same labels but no longer publishes or consumes.
        return self.kubectl('get', 'pods', '-l', selector, '--field-selector',
                            'status.phase!=Succeeded,status.phase!=Failed', '-o', 'name',
                            namespace=namespace).stdout.split()

    def wait(self, what, done, timeout):
        deadline = self.clock() + timeout
        while not done():
            if self.clock() >= deadline:
                raise ConversionError(f'timed out after {timeout}s waiting for {what}')
            self.sleep(POLL_SECONDS)


def busy(queues, names):
    return [name for name in names if name in queues and name not in LATEST_ONLY
            and queues[name]['messages_ready'] + queues[name]['messages_unacknowledged']]


def bindings_to(definitions, vhost, names):
    found = [binding for binding in definitions.get('bindings', [])
             if binding['vhost'] == vhost and binding['destination_type'] == 'queue'
             and binding['destination'] in names]
    return sorted(found, key=lambda b: (b['source'], b['destination'], b['routing_key'], json.dumps(b['arguments'])))


def quorum_definitions(definitions, vhost, names):
    queues = []
    for queue in definitions.get('queues', []):
        if queue['vhost'] == vhost and queue['name'] in names:
            # The export records the type twice, as a field and as an argument.
            arguments = {**queue.get('arguments', {}), 'x-queue-type': 'quorum'}
            if queue['name'] in QUEUES:
                # Without a delivery limit, a quorum queue keeps a message that repeatedly fails, as a classic queue
                # does, instead of dropping it. Core's per-pod queues keep the arguments Core declares them with.
                arguments['x-delivery-limit'] = -1
            queues.append({**queue, 'type': 'quorum', 'arguments': arguments})
    return queues


def publishers(cluster, definitions):
    """Connected broker users that may publish to the ilm exchange, from which ILM's queues receive messages."""
    vhost = cluster.args.vhost
    write = {p['user']: p['write'] for p in definitions.get('permissions', []) if p['vhost'] == vhost}
    out = cluster.rabbitmqctl('list_connections', '--formatter', 'json', 'user', 'vhost').stdout
    return sorted({connection['user'] for connection in json.loads(out)
                   if connection['vhost'] == vhost and write.get(connection['user'])
                   and re.search(write[connection['user']], 'ilm')})


def write_private(path, data):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as file:
        json.dump(data, file)


def save_state(state):
    temporary = STATE_FILE + '.tmp'
    if os.path.exists(temporary):
        os.remove(temporary)
    write_private(temporary, state)
    os.replace(temporary, STATE_FILE)


def load_state(cluster):
    if not os.path.exists(STATE_FILE):
        return None
    with open(STATE_FILE) as file:
        state = json.load(file)
    if state['identity'] != identity(cluster):
        raise ConversionError(f"{STATE_FILE} belongs to {state['identity']}; run this script in another directory")
    return state


def identity(cluster):
    # The UID tells apart two installations with the same names in different Kubernetes clusters.
    uid = cluster.kubectl('get', 'service', HEADLESS_SERVICE, '-o', 'jsonpath={.metadata.uid}').stdout
    args = cluster.args
    return {'namespace': args.namespace, 'ilm_namespace': args.ilm_namespace, 'vhost': args.vhost, 'pod': args.pod,
            'broker': uid}


def pause(cluster, workloads):
    for kind, name, count in workloads:
        if count:
            print(f'Scaling {kind}/{name} to 0')
            cluster.scale(kind, name, 0)
    for kind, name, _ in workloads:
        # Terminating pods still publish and consume; wait until they are gone, not only for the replica count.
        cluster.wait(f'the pods of {kind}/{name} to stop', lambda k=kind, n=name: not cluster.pods(k, n),
                     cluster.args.drain_timeout)


def resume(cluster, workloads):
    # Core first, so that the queues have their consumer before the producers publish again.
    for kind, name, count in reversed(workloads):
        if count:
            print(f'Scaling {kind}/{name} back to {count}')
            cluster.scale(kind, name, count)


def prepare(cluster, state, classic, instance_queues):
    args = cluster.args
    producers, core = state['workloads'][:-1], state['workloads'][-1:]
    # Core's init container provisions its per-pod queue through provisioning, so provisioning keeps running with
    # Core until the queues are empty. It acts only on enrollments, which come through the stopped API gateway.
    provisioning = [workload for workload in producers if workload[1] == PROVISIONING]
    pause(cluster, [workload for workload in producers if workload[1] != PROVISIONING])
    # An interrupted earlier run can have stopped either of them already; Core has to run to empty the queues.
    resume(cluster, [(kind, name, count) for kind, name, count in provisioning + core
                     if count and not cluster.replicas(kind, name, args.ilm_namespace)])
    print('Waiting for Core to empty the queues')
    cluster.wait('the queues to empty', lambda: not busy(cluster.queues(), classic + instance_queues),
                 args.drain_timeout)
    pause(cluster, provisioning + core)
    # Core declares its per-pod queues when it starts, possibly under new pod names, so they are listed only now.
    queues = cluster.queues()
    instance_queues = [name for name, queue in queues.items()
                       if INSTANCE_QUEUE.match(name) and queue['type'] == 'classic']
    left = busy(queues, classic + instance_queues)
    if left:
        raise ConversionError(f'queues {left} received messages while Core stopped')
    definitions = cluster.definitions()
    # A message published while a queue is deleted is unroutable and lost, so no publisher may be left.
    connected = []

    def quiet():
        connected[:] = publishers(cluster, definitions)
        return not connected
    try:
        cluster.wait('the publishers to disconnect', quiet, args.drain_timeout)
    except ConversionError:
        raise ConversionError(f'broker users {connected} are still connected and may publish to ILM\'s queues; '
                              'stop the clients that use them') from None
    backup = f"rabbitmq-definitions-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.json"
    write_private(backup, definitions)
    print(f'Saved the broker definitions, which include password hashes, to {backup}')
    # A per-pod queue can have expired since the inspection; only exported queues can be declared again.
    exported = {queue['name'] for queue in definitions.get('queues', []) if queue['vhost'] == args.vhost}
    instance_queues = [name for name in instance_queues if name in exported]
    targets = classic + instance_queues
    bindings = bindings_to(definitions, args.vhost, targets)
    sources = {binding['source'] for binding in bindings}
    vhost = next((v for v in definitions.get('vhosts', []) if v['name'] == args.vhost), {})
    state = {**state, 'phase': 'converting', 'classic': classic, 'instance_queues': instance_queues,
             # An auto-delete exchange goes with its last binding, so the sources of the bindings are kept too.
             'exchanges': [exchange for exchange in definitions.get('exchanges', [])
                           if exchange['vhost'] == args.vhost and exchange['name'] in sources],
             'default_queue_type': vhost.get('default_queue_type')
                                   or vhost.get('metadata', {}).get('default_queue_type') or 'classic',
             'originals': [queue for queue in definitions.get('queues', [])
                           if queue['vhost'] == args.vhost and queue['name'] in targets],
             'queues': quorum_definitions(definitions, args.vhost, targets),
             'bindings': bindings}
    save_state(state)
    return state


def hold(cluster, state):
    """Catch what the exchanges cannot route while queues are missing, instead of dropping it."""
    vhost = cluster.args.vhost
    sources = sorted({binding['source'] for binding in state['bindings']})
    if not sources:
        return
    cluster.rabbitmqctl('import_definitions', stdin=json.dumps({
        # The exchange deletes itself with its only binding, when the hold queue is deleted.
        'exchanges': [{'name': HOLD, 'vhost': vhost, 'type': 'fanout', 'durable': True, 'auto_delete': True,
                       'internal': False, 'arguments': {}}],
        # A quorum queue keeps every message across the broker restart of helm upgrade, persistent or not.
        'queues': [{'name': HOLD, 'vhost': vhost, 'durable': True, 'auto_delete': False,
                    'arguments': {'x-queue-type': 'quorum', 'x-delivery-limit': -1}}],
        'bindings': [{'source': HOLD, 'vhost': vhost, 'destination': HOLD, 'destination_type': 'queue',
                      'routing_key': '', 'arguments': {}}]}))
    cluster.wait('the hold queue', lambda: HOLD in cluster.queues(), 120)
    pattern = '^(' + '|'.join(re.escape(source) for source in sources) + ')$'
    cluster.rabbitmqctl('set_policy', '-p', vhost, '--apply-to', 'exchanges', '--priority', '1000', HOLD, pattern,
                        json.dumps({'alternate-exchange': HOLD}))


def policies(cluster):
    out = cluster.rabbitmqctl('list_policies', '-p', cluster.args.vhost, '--formatter', 'json').stdout
    return {policy['name'] for policy in json.loads(out)}


def release(cluster):
    vhost = cluster.args.vhost
    if HOLD not in cluster.queues():
        return
    cluster.rabbitmqctl('clear_policy', '-p', vhost, HOLD, check=False)
    if HOLD in policies(cluster):
        print(f'Warning: the policy {HOLD!r} could not be cleared; clear it, then inspect and delete the queue {HOLD!r}')
        return
    cluster.sleep(STATISTICS_SECONDS)
    queue = cluster.queues()[HOLD]
    if queue['messages_ready'] + queue['messages_unacknowledged']:
        print(f'Warning: messages that could not be routed while the queues were converted are kept in queue '
              f'{HOLD!r}; inspect them, then delete the queue')
    else:
        cluster.rabbitmqctl('delete_queue', '-p', vhost, HOLD)


def delete_classic(cluster, state):
    vhost = cluster.args.vhost
    targets = state['classic'] + state['instance_queues']
    queues = cluster.queues()
    # Until a queue is declared again as quorum, a rollback can declare every recorded deletion again as it was.
    reversible = not any(queues.get(name, {}).get('type') == 'quorum' for name in targets)
    deleted = state.setdefault('deleted', [])
    # First the queues remote proxies publish to, Core's per-pod queues and core, which can still receive a message
    # while ILM is stopped.
    reachable = [name for name in state['instance_queues'] + ['core'] if name in targets]
    for name in reachable + [name for name in targets if name not in reachable]:
        if queues.get(name, {}).get('type') != 'classic':
            continue
        # Recorded before the deletion, so that an interruption cannot hide it from a rollback. Declaring a queue
        # that still exists again changes nothing.
        if name not in deleted:
            deleted.append(name)
            save_state(state)
        drained = () if name in LATEST_ONLY else ('--if-empty',)
        result = cluster.rabbitmqctl('delete_queue', '-p', vhost, *drained, name, check=False)
        if 'No such queue' in result.stderr:
            continue
        queue = cluster.queues().get(name)
        # A lost response can hide a deletion that happened, so the broker decides.
        if not result.returncode or queue is None:
            if result.returncode:
                raise ConversionError(f'deleting queue {name} failed: {result.stderr.strip()}')
            continue
        if name in reachable and reversible and queue['type'] == 'classic' and queue['messages_ready']:
            raise RolledBack(f'a message reached the queue {name} while ILM was stopped', list(deleted))
        raise ConversionError(f'deleting queue {name} failed: {result.stderr.strip()}')


def restore(cluster, state, names):
    """Declare the queues a rolled-back run already deleted again as they were, with their bindings."""
    cluster.rabbitmqctl('update_vhost_metadata', cluster.args.vhost, '--default-queue-type',
                        state['default_queue_type'])
    if not names:
        return
    cluster.rabbitmqctl('import_definitions', stdin=json.dumps({
        'exchanges': state['exchanges'],
        'queues': [queue for queue in state['originals'] if queue['name'] in names]}))
    cluster.wait('the restored queues', lambda: all(name in cluster.queues() for name in names), 120)
    cluster.rabbitmqctl('import_definitions', stdin=json.dumps({
        'bindings': [binding for binding in state['bindings'] if binding['destination'] in names]}))


def complete(cluster, state):
    vhost = cluster.args.vhost
    hold(cluster, state)
    delete_classic(cluster, state)
    cluster.rabbitmqctl('update_vhost_metadata', vhost, '--default-queue-type', 'quorum')
    cluster.rabbitmqctl('import_definitions', stdin=json.dumps({'queues': state['queues']}))
    targets = state['classic'] + state['instance_queues']
    def converted():
        queues = cluster.queues()
        return all(queues.get(name, {}).get('type') == 'quorum' for name in targets)
    cluster.wait('the quorum queues', converted, 120)
    cluster.rabbitmqctl('import_definitions', stdin=json.dumps({'exchanges': state['exchanges'],
                                                                'bindings': state['bindings']}))

    def restored():
        live = bindings_to(cluster.definitions(), vhost, targets)
        return all(binding in live for binding in state['bindings'])
    cluster.wait('the bindings', restored, 120)
    release(cluster)
    print(f"Converted {len(targets)} queues to quorum queues and restored {len(state['bindings'])} bindings")
    resume(cluster, state['workloads'])


def grow_volumes(cluster):
    kubectl = cluster.kubectl
    for index in range(cluster.replicas('statefulset', BROKER) or 0):
        claim = f'data-{BROKER}-{index}'
        size = kubectl('get', 'pvc', claim, '-o', 'jsonpath={.spec.resources.requests.storage}', check=False)
        if size.returncode or size.stdout != OLD_VOLUME_SIZE:
            continue
        storage_class = kubectl('get', 'pvc', claim, '-o', 'jsonpath={.spec.storageClassName}').stdout
        # Reading a StorageClass needs cluster-wide access; without it the volume is treated as not expandable.
        expandable = storage_class and kubectl('get', 'storageclass', storage_class, '-o',
                                               'jsonpath={.allowVolumeExpansion}', check=False).stdout == 'true'
        if expandable:
            kubectl('patch', 'pvc', claim, '-p',
                    json.dumps({'spec': {'resources': {'requests': {'storage': NEW_VOLUME_SIZE}}}}))
            print(f'Growing persistentvolumeclaim/{claim} to {NEW_VOLUME_SIZE}')
        else:
            print(f'Warning: the StorageClass of persistentvolumeclaim/{claim} does not allow volume expansion, or '
                  f'cannot be read; it keeps {OLD_VOLUME_SIZE}')


def prepare_statefulset(cluster):
    """Release the broker's StatefulSet when a field that only a new StatefulSet can change differs."""
    found = cluster.kubectl('get', 'statefulset', BROKER, '-o', 'jsonpath={.spec.podManagementPolicy} '
                            '{.spec.volumeClaimTemplates[0].spec.resources.requests.storage}', check=False)
    if found.returncode:
        # Gone already, for example released by an earlier run; any other error must not pass as prepared.
        if 'NotFound' in found.stderr:
            return
        raise ConversionError(f'kubectl get statefulset {BROKER} failed: {found.stderr.strip()}')
    policy, _, size = found.stdout.partition(' ')
    if size == OLD_VOLUME_SIZE:
        grow_volumes(cluster)
    # Every StatefulSet of an earlier chart starts its pods in order; one that starts them in parallel is current.
    if policy == POD_MANAGEMENT_POLICY:
        return
    cluster.kubectl('delete', 'statefulset', BROKER, '--cascade=orphan')
    print(f'Deleted statefulset/{BROKER} and kept its pods, so that helm upgrade can create it with its new start '
          f'order and volume template; run helm upgrade now')


def inspect(cluster, fresh):
    vhost = cluster.args.vhost
    queues = cluster.queues()
    if 'core' not in queues:
        raise ConversionError(f'virtual host {vhost!r} has no ILM queues; check --vhost')
    offline = [name for name, queue in queues.items()
               if (name in QUEUES or INSTANCE_QUEUE.match(name)) and queue['type'] not in ('classic', 'quorum')]
    if offline:
        raise ConversionError(f'queues {offline} are not online; start every broker node first')
    classic = [name for name in QUEUES if queues.get(name, {}).get('type') == 'classic']
    instance_queues = [name for name, queue in queues.items()
                       if INSTANCE_QUEUE.match(name) and queue['type'] == 'classic']
    if fresh and (classic or instance_queues):
        exchanges = json.loads(cluster.rabbitmqctl('list_exchanges', '-p', vhost, '--formatter', 'json',
                                                   'name').stdout)
        if HOLD in queues or HOLD in policies(cluster) or HOLD in {exchange['name'] for exchange in exchanges}:
            raise ConversionError(f'a queue, exchange or policy named {HOLD!r} exists; inspect and remove it first')
    return classic, instance_queues


def check_single_cluster(cluster):
    """Refuse broker replicas that run as brokers of their own: converting one would leave the others behind."""
    seed = f'rabbit@{BROKER}-0'
    separate = []
    for index in range(1, cluster.replicas('statefulset', BROKER) or 1):
        pod = f'{BROKER}-{index}'
        status = cluster.rabbitmqctl('cluster_status', '--formatter', 'json', check=False, pod=pod)
        # A node that never joined the first one also never started serving clients, so it holds no messages.
        if status.returncode:
            continue
        if seed not in json.loads(status.stdout).get('running_nodes', []):
            separate.append(pod)
    if separate:
        raise ConversionError(f'the broker pods {separate} run as brokers of their own, not in one cluster with '
                              f'{BROKER}-0, and may hold messages; see "Separate broker nodes" in the upgrade guide')


def workloads_of(cluster):
    namespace = cluster.args.ilm_namespace
    producers = [(kind, name, count) for kind, name in PRODUCERS
                 if (count := cluster.replicas(kind, name, namespace)) is not None]
    core = [(kind, name, count) for kind, name in CORE
            if (count := cluster.replicas(kind, name, namespace)) is not None]
    if len(core) != 1:
        raise ConversionError(f'expected exactly one Core workload (deployment/core-deployment or statefulset/core) '
                              f'in namespace {namespace!r}; pass --ilm-namespace when ILM runs in another namespace '
                              f'than the broker')
    return producers + core


def main(argv=None, cluster_factory=Cluster):
    parser = argparse.ArgumentParser(description="Prepare ILM's bundled RabbitMQ for the upgrade from 2.20.0 to 2.21.0.")
    parser.add_argument('--namespace', required=True, help='namespace of the RabbitMQ broker')
    parser.add_argument('--ilm-namespace', help='namespace of the ILM workloads (default: the broker namespace)')
    parser.add_argument('--vhost', default='/', help='RabbitMQ virtual host of the platform (default: /)')
    parser.add_argument('--pod', default='messaging-statefulset-0', help='RabbitMQ pod to run rabbitmqctl in')
    parser.add_argument('--drain-timeout', type=int, default=600,
                        help='seconds to wait for the queues to empty and the components to stop (default: 600)')
    parser.add_argument('--kubectl', default='kubectl', help='kubectl binary')
    args = parser.parse_args(argv)
    args.ilm_namespace = args.ilm_namespace or args.namespace
    cluster = cluster_factory(args)

    try:
        state = load_state(cluster)
        if state is None or state['phase'] == 'pausing':
            classic, instance_queues = inspect(cluster, fresh=state is None)
            if not classic and not instance_queues:
                if state:
                    resume(cluster, state['workloads'])
                    os.remove(STATE_FILE)
                print('All ILM queues are quorum queues already')
                cluster.rabbitmqctl('update_vhost_metadata', cluster.args.vhost, '--default-queue-type', 'quorum')
                prepare_statefulset(cluster)
                return 0
            if state is None:
                check_single_cluster(cluster)
                # Saved before the first scale-down, so that an interrupted run still knows the replica counts.
                state = {'identity': identity(cluster), 'phase': 'pausing', 'workloads': workloads_of(cluster)}
                save_state(state)
        else:
            print(f'Continuing the conversion recorded in {STATE_FILE}')
    except ConversionError as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1

    if state['phase'] == 'pausing':
        try:
            state = prepare(cluster, state, classic, instance_queues)
        except (ConversionError, OSError) as error:
            resume(cluster, state['workloads'])
            os.remove(STATE_FILE)
            print(f'Error: {error}. Nothing was converted.', file=sys.stderr)
            return 1

    try:
        complete(cluster, state)
    except RolledBack as error:
        restore(cluster, state, error.deleted)
        release(cluster)
        # Back to pausing before anything starts, so that an interrupted resume is followed by a new drain.
        save_state({'identity': state['identity'], 'phase': 'pausing', 'workloads': state['workloads']})
        resume(cluster, state['workloads'])
        os.remove(STATE_FILE)
        print(f'Error: {error}. Nothing was converted; ILM runs again and Core processes the message. Run this '
              f'script again.', file=sys.stderr)
        return 1
    except ConversionError as error:
        print(f'Error: {error}. ILM stays stopped; fix the cause and run this script again in this directory to '
              f'finish the conversion.', file=sys.stderr)
        return 1
    os.remove(STATE_FILE)
    try:
        prepare_statefulset(cluster)
    except ConversionError as error:
        print(f'Error: {error}. The queues are converted; run this script again to prepare the volume.',
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
