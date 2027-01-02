"""The ILM chart renders the same objects as before Core got its own chart, with values files that were converted."""
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest import mock

import yaml

import helm_render
from helm_render import commit_charts, connectors_jobs, render, render_commit
from values_converter import convert

# The last commit in which the templates of Core belong to the ILM chart
BASELINE_COMMIT = 'adebdb7ad556aaec6e94adaa4f8b997e7faca482'

ABSENT = '<absent>'
# The objects that Core had in the ILM chart. Core's chart may change them, and its own tests cover them.
CORE_OBJECTS = {
    ('Deployment', 'core-deployment'),
    ('StatefulSet', 'core'),
    ('Pod', 'czertainly-develop-platform-core-test-connection'),
    # with the nameOverride of a variant
    ('Pod', 'czertainly-develop-custom-core-test-connection'),
    ('Pod', 'czertainly-develop-ilm-test-connection'),
    # with the fullnameOverride of a variant
    ('Pod', 'custom-full-test-connection'),
    ('Service', 'core-service'),
    ('Service', 'core-service-headless'),
    ('Secret', 'core-secret'),
    ('ConfigMap', 'core-scripts-configmap'),
    ('ServiceAccount', 'ilm-sa'),
}
# The job of the baseline that registers the connectors. The job of the tree has another name and is covered by
# test_registration_jobs.py.
CONNECTORS_HOOK = ('Job', 'czertainly-develop-register-connectors-job')


@dataclass(frozen=True)
class AllowedChange:
    """A field of the given objects that may have another value."""
    objects: frozenset
    path: tuple

    def covers(self, key, difference, _):
        path, old, new = difference
        return key in self.objects and path == self.path and ABSENT not in (old, new)


@dataclass(frozen=True)
class AllowedMove:
    """A field of the given objects that goes while another one comes with the same value."""
    objects: frozenset
    old_path: tuple
    new_path: tuple

    def covers(self, key, difference, differences_of_object):
        path, old, new = difference
        value = old if path == self.old_path else new
        both = ((self.old_path, value, ABSENT), (self.new_path, ABSENT, value))
        return key in self.objects and difference in both and all(half in differences_of_object for half in both)


@dataclass(frozen=True)
class AllowedAddition:
    """A field of an object that may come with the given value."""
    key: tuple
    path: tuple
    value: list

    def covers(self, key, difference, _):
        return key == self.key and difference == (self.path, ABSENT, self.value)


POD_ANNOTATIONS = ('spec', 'template', 'metadata', 'annotations')
# The fields of the other objects that may differ with every values file.
ALLOWED_CHANGES = (
    AllowedMove(frozenset({('Ingress', 'czertainly-develop-platform-core')}),
                ('metadata', 'annotations', 'kubernetes.io/ingress.class'), ('spec', 'ingressClassName')),
)
# The gateway hashes its configuration with the header of the global values, which did not hold it before.
GATEWAY_CHECKSUM = AllowedChange(frozenset({('Deployment', 'api-gateway-deployment')}),
                                 (*POD_ANNOTATIONS, 'checksum/config'))
# The authentication service reads the trusted certificates also when only the values of Core hold them.
AUTH_DEPLOYMENT = ('Deployment', 'auth-deployment')
AUTH_TRUST = (
    AllowedAddition(AUTH_DEPLOYMENT, ('spec', 'template', 'spec', 'volumes'), [
        {'name': 'trusted-certificates-volume', 'secret': {'defaultMode': 420, 'secretName': 'trusted-certificates'}}]),
    AllowedAddition(AUTH_DEPLOYMENT, ('spec', 'template', 'spec', 'containers', 0, 'volumeMounts'), [
        {'name': 'trusted-certificates-volume', 'mountPath': '/etc/ssl/certs', 'readOnly': True}]),
)

KEYCLOAK = {'global': {'keycloak': {'enabled': True, 'clientSecret': 'kc-secret'}, 'hostName': 'ilm.example.com'}}
MCP = {'global': {'mcp': {'enabled': True, 'clientSecret': 'mcp-secret'}}}
EXTERNAL_MESSAGING = {
    'messaging': {'external': {'enabled': True, 'host': 'broker.example.com', 'amqp': {'port': 5671}},
                  'username': 'u', 'password': 'p'},
    'global': {'messaging': {'coreUsername': 'cu', 'corePassword': 'cp', 'provisionerUsername': 'pu',
                             'provisionerPassword': 'pp', 'proxyUsername': 'xu', 'proxyPassword': 'xp'}},
}

AUTOSCALING = {'enabled': True, 'minReplicas': 2, 'maxReplicas': 5, 'targetCPUUtilizationPercentage': 70}


def merged(values, *changes):
    result = deepcopy(values)
    for change in changes:
        for key, value in change.items():
            is_map = isinstance(value, dict) and isinstance(result.get(key), dict)
            result[key] = merged(result[key], value) if is_map else deepcopy(value)
    return result


def variants(certificate):
    """Changes of the basic values, each with a setting whose place or reader changes."""
    return {
        'statefulset': {'workloadType': 'StatefulSet', 'global': {'replicaCount': 2}},
        'keycloak': KEYCLOAK,
        'keycloak and MCP': merged(KEYCLOAK, MCP),
        'generated administrator certificate': {'registerAdmin': {'source': 'generated'}},
        'no administrator': {'registerAdmin': {'enabled': False}},
        'administrator name': {'registerAdmin': {'admin': {'username': 'someone'}}},
        'host name': {'hostName': 'ilm.example.com'},
        'trusted certificates': {'global': {'trusted': {'certificates': ''}},
                                 'trusted': {'certificates': certificate}},
        'certificate header': {'auth': {'header': {'certificate': 'X-Foo'}}},
        'certificate header in the gateway configuration': {
            'auth': {'header': {'certificate': 'X-Foo'}}, 'apiGateway': {'logging': {'request': True}}},
        'external messaging': EXTERNAL_MESSAGING,
        'ingress': {'ingress': {'enabled': True}},
        'ingress with a host name': {'ingress': {'enabled': True}, 'hostName': 'ilm.example.com'},
        'both host names': merged(KEYCLOAK, {'ingress': {'enabled': True}, 'hostName': 'other.example.com'}),
        'full name': {'fullnameOverride': 'custom-full'},
        'name': {'nameOverride': 'custom-core'},
        'empty name': {'nameOverride': ''},
        'name without a value': {'nameOverride': None},
        'autoscaling': {'autoscaling': AUTOSCALING, 'apiGateway': {'autoscaling': AUTOSCALING},
                        'authService': {'autoscaling': AUTOSCALING}},
        'dependency tags': {'tags': {'api-gateway': True, 'fe': True, 'auth': True, 'opa': True, 'scheduler': True,
                                     'messaging': True, 'notification-provider': True}},
        'image and database': {'image': {'tag': '1.2.3'}, 'database': {'existingSecret': 'my-db'}},
    }


def old_values():
    """Values files in the old layout by name, as text."""
    chart = commit_charts(BASELINE_COMMIT) / 'ilm'
    files = {file.name: file.read_text() for file in sorted((chart / 'ci').glob('*.yaml'))}
    basic = yaml.safe_load(files['develop-basic-values.yaml'])
    certificate = yaml.safe_load((chart / 'values.yaml').read_text())['registerAdmin']['admin']['certificate']
    changed = {name: yaml.safe_dump(merged(basic, change), sort_keys=False)
               for name, change in variants(certificate).items()}
    return {'no values': '', 'nothing but the ingress': 'ingress:\n  enabled: true\n', **files, **changed}


def with_demo(values):
    """The values with the switch for the test certificates, which were defaults. The converter does not set it."""
    return merged(values, {'core': {'demo': {'enabled': True}}})


def by_name(objects):
    result = {(obj['kind'], obj['metadata']['name']): obj for obj in objects}
    if len(result) != len(objects):
        raise AssertionError('Two objects have the same kind and name')
    return result


def comparable(value):
    """Hide the password that the registration job draws anew in every render."""
    return re.sub(r'PASS=\w{20} ', 'PASS=<random> ', value) if isinstance(value, str) else value


def differences(old, new, path=()):
    """The path, the old and the new value of every field that differs."""
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(old.keys() | new.keys()):
            yield from differences(old.get(key, ABSENT), new.get(key, ABSENT), (*path, key))
    elif isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        for index, pair in enumerate(zip(old, new)):
            yield from differences(*pair, (*path, index))
    elif type(old) is not type(new) or comparable(old) != comparable(new):
        yield path, old, new


def platform_objects(before, after):
    """Both sides without the objects of Core. A new object is one of Core when it has the label of Core's chart."""
    core = CORE_OBJECTS | {key for key, obj in after.items() if key not in before
                           and ((obj['metadata'].get('labels') or {}).get('helm.sh/chart') or '').startswith('core-')}
    return tuple({key: obj for key, obj in objects.items() if key not in core} for objects in (before, after))


def allowed_changes(values):
    """The changes that values in the old layout may cause."""
    header_moves = values.get('auth', {}).get('header', {}).get('certificate')
    global_trust = values.get('global', {}).get('trusted', {}).get('certificates')
    return (*ALLOWED_CHANGES, *((GATEWAY_CHECKSUM,) if header_moves else ()), *(() if global_trust else AUTH_TRUST))


def unexpected_changes(before, after, allowed=ALLOWED_CHANGES):
    for key in sorted(before.keys() & after.keys()):
        found = list(differences(before[key], after[key]))
        for path, old, new in found:
            if not any(change.covers(key, (path, old, new), found) for change in allowed):
                yield f'{"/".join(key)} {".".join(map(str, path))}: {str(old)[:200]!r} -> {str(new)[:200]!r}'


class CoreChartMoveTest(unittest.TestCase):
    maxDiff = None

    def test_converted_values_render_the_same_objects(self):
        for name, text in old_values().items():
            with self.subTest(values=name):
                values = yaml.safe_load(text) or {}
                before, after = platform_objects(
                    by_name(render_commit(BASELINE_COMMIT, values)),
                    by_name(render('ilm', with_demo(yaml.safe_load(convert(text)) or {}))))
                jobs = by_name(connectors_jobs(after.values()))
                self.assertEqual(CONNECTORS_HOOK in before, len(jobs) == 1)
                before.pop(CONNECTORS_HOOK, None)
                after = {key: obj for key, obj in after.items() if key not in jobs}
                self.assertEqual(sorted(before), sorted(after))
                self.assertEqual([], list(unexpected_changes(before, after, allowed_changes(values))))

    def test_statefulset_variant_has_two_replicas(self):
        values = yaml.safe_load(old_values()['statefulset'])
        core = by_name(render_commit(BASELINE_COMMIT, values))['StatefulSet', 'core']
        self.assertEqual(2, core['spec']['replicas'])


class ComparisonTest(unittest.TestCase):
    """The comparison itself: what it lets pass and what it reports."""

    def changes(self, kind, name, old, new):
        return list(unexpected_changes({(kind, name): old}, {(kind, name): new}))

    def test_objects_of_core_are_not_compared(self):
        old, new = ({'metadata': {'labels': {'helm.sh/chart': chart, 'changed': chart}}}
                    for chart in ('ilm-1', 'core-1'))
        key = ('Service', 'core-service')
        self.assertEqual(({}, {}), platform_objects({key: old}, {key: new}))
        self.assertEqual(({}, {}), platform_objects({}, {('PodDisruptionBudget', 'new-in-the-chart-of-core'): new}))
        # An object that Core's chart no longer has is not missed either.
        self.assertEqual(({}, {}), platform_objects({('Secret', 'core-secret'): old}, {}))

    def test_objects_of_the_platform_are_compared(self):
        key = ('Service', 'auth-service')
        old, new = ({'metadata': {'labels': {'helm.sh/chart': 'ilm-1', 'changed': value}}} for value in 'ab')
        before, after = platform_objects({key: old}, {key: new})
        self.assertEqual(1, len(list(unexpected_changes(before, after))))
        # The label of Core's chart does not hide an object that was there before.
        relabelled = {'metadata': {'labels': {'helm.sh/chart': 'core-1'}}}
        self.assertEqual(({key: old}, {key: relabelled}), platform_objects({key: old}, {key: relabelled}))
        # A new object without the label of Core's chart is compared, also when it has no labels.
        for labels in ({'helm.sh/chart': 'ilm-1'}, {'helm.sh/chart': None}, None):
            added = {('ConfigMap', 'new-in-the-platform'): {'metadata': {'labels': labels}}}
            self.assertEqual(({}, added), platform_objects({}, added))

    def test_a_field_that_may_change_may_not_come_or_go(self):
        key = ('Deployment', 'api-gateway-deployment')
        there = {'spec': {'template': {'metadata': {'annotations': {'checksum/config': 'a'}}}}}
        gone = {'spec': {'template': {'metadata': {'annotations': {}}}}}
        for before, after in ((there, gone), (gone, there)):
            self.assertEqual(1, len(list(unexpected_changes({key: before}, {key: after}, (GATEWAY_CHECKSUM,)))))

    def test_a_field_that_may_move_has_to_keep_its_value(self):
        key = ('Ingress', 'a')
        move = AllowedMove(frozenset({key}), ('old',), ('new',))
        cases = {
            'moved': ({'old': 'x'}, {'new': 'x'}, 0),
            'moved with another value': ({'old': 'x'}, {'new': 'y'}, 2),
            'gone': ({'old': 'x'}, {}, 1),
            'come': ({}, {'new': 'x'}, 1),
            'changed': ({'old': 'x'}, {'old': 'y'}, 1),
            'moved back': ({'new': 'x'}, {'old': 'x'}, 2),
            'moved beside another change': ({'old': 'x', 'b': 1}, {'new': 'x', 'b': 2}, 1),
        }
        for name, (old, new, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(expected, len(list(unexpected_changes({key: old}, {key: new}, (move,)))))
        self.assertEqual(2, len(list(unexpected_changes({('Ingress', 'b'): {'old': 'x'}},
                                                        {('Ingress', 'b'): {'new': 'x'}}, (move,)))))

    def test_a_field_that_may_come_has_to_have_its_value(self):
        addition = AllowedAddition(('Deployment', 'a'), ('new',), ['x'])
        cases = {'come': ({}, {'new': ['x']}, 0), 'come with another value': ({}, {'new': ['y']}, 1),
                 'changed': ({'new': ['y']}, {'new': ['x']}, 1), 'gone': ({'new': ['x']}, {}, 1)}
        for name, (old, new, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(expected, len(list(unexpected_changes({addition.key: old}, {addition.key: new},
                                                                       (addition,)))))

    def test_selectors_and_pod_labels_may_not_change(self):
        old, new = ({'spec': {'selector': {'matchLabels': {'app.kubernetes.io/version': version}},
                              'template': {'metadata': {'labels': {'helm.sh/chart': version}}}}}
                    for version in ('1', '2'))
        self.assertEqual(2, len(self.changes('Deployment', 'auth-deployment', old, new)))

    def test_gateway_checksum_may_change_only_when_the_header_moves(self):
        key = ('Deployment', 'api-gateway-deployment')
        before, after = ({key: {'spec': {'template': {'metadata': {'annotations': {'checksum/config': checksum}}}}}}
                         for checksum in 'ab')
        header = {'header': {'certificate': 'X-Foo'}}
        for values, expected in (({'auth': header}, 0), ({'global': {'auth': header}}, 1), ({}, 1)):
            with self.subTest(values=values):
                self.assertEqual(expected, len(list(unexpected_changes(before, after, allowed_changes(values)))))

    def test_type_and_length_count(self):
        self.assertEqual(3, len(self.changes('ConfigMap', 'a', {'a': 1, 'b': [1], 'c': 1},
                                             {'a': True, 'b': [1, 2]})))

    def test_random_password_does_not_count(self):
        old, new = ({'args': [f'PASS={letter * 20} && run']} for letter in 'ab')
        self.assertEqual([], self.changes('Job', 'register', old, new))


class MissingCommitTest(unittest.TestCase):
    """A shallow clone, as a workflow checks it out, lacks the baseline commit."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='ilm-shallow-clone-')
        self.addCleanup(tmp.cleanup)
        source, clone = Path(tmp.name) / 'source', Path(tmp.name) / 'clone'
        self.git('init', '--quiet', source)
        for version in ('1', '2'):
            (source / 'charts').mkdir(exist_ok=True)
            (source / 'charts' / 'version').write_text(version)
            self.git('-C', source, 'add', 'charts')
            self.git('-C', source, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                     '-c', 'commit.gpgsign=false', 'commit', '--quiet', '-m', version)
        self.earlier = self.git('-C', source, 'rev-parse', 'HEAD~1')
        self.git('clone', '--quiet', '--depth', '1', source.as_uri(), clone)
        root = mock.patch.object(helm_render, 'ROOT', clone)
        root.start()
        self.addCleanup(root.stop)

    def git(self, *args):
        return subprocess.run(['git', *map(str, args)], check=True, capture_output=True, text=True).stdout.strip()

    def test_missing_commit_is_fetched(self):
        self.assertFalse(helm_render._has_commit(self.earlier))
        self.assertEqual('1', (commit_charts(self.earlier) / 'version').read_text())

    def test_unknown_commit_names_the_command_that_fetches_it(self):
        missing = '0' * 40
        with self.assertRaisesRegex(AssertionError, f'git fetch {helm_render.REPOSITORY_URL} {missing}'):
            commit_charts(missing)


if __name__ == '__main__':
    unittest.main()
