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
from helm_render import commit_charts, render, render_commit
from values_converter import convert

# The last commit in which the templates of Core belong to the ILM chart
BASELINE_COMMIT = 'adebdb7ad556aaec6e94adaa4f8b997e7faca482'

ABSENT = '<absent>'
TEST_PODS = {('Pod', 'czertainly-develop-platform-core-test-connection'),
             # with the nameOverride of a variant
             ('Pod', 'czertainly-develop-custom-core-test-connection'),
             ('Pod', 'czertainly-develop-ilm-test-connection')}
CORE_WORKLOADS = {('Deployment', 'core-deployment'), ('StatefulSet', 'core')}
CORE_OBJECTS = CORE_WORKLOADS | TEST_PODS | {
    ('Service', 'core-service'),
    ('Service', 'core-service-headless'),
    ('Secret', 'core-secret'),
    ('ConfigMap', 'core-scripts-configmap'),
    ('ServiceAccount', 'ilm-sa'),
}


@dataclass(frozen=True)
class AllowedChange:
    """A field of the given objects that may have another value, or another value only by the replacement of a text."""
    objects: frozenset
    path: tuple
    replacement: tuple = ()

    def covers(self, key, path, old, new):
        if key not in self.objects or path != self.path or ABSENT in (old, new):
            return False
        return not self.replacement or (isinstance(old, str) and old.replace(*self.replacement) == new)


POD_ANNOTATIONS = ('spec', 'template', 'metadata', 'annotations')
ALLOWED_CHANGES = (
    AllowedChange(frozenset(CORE_OBJECTS), ('metadata', 'labels', 'helm.sh/chart')),
    AllowedChange(frozenset(CORE_OBJECTS), ('metadata', 'labels', 'app.kubernetes.io/version')),
    # Core's chart hashes the values, because the templates that were hashed before are not in it.
    AllowedChange(frozenset(CORE_WORKLOADS), (*POD_ANNOTATIONS, 'checksum/trusted-certificates-local')),
    AllowedChange(frozenset(CORE_WORKLOADS), (*POD_ANNOTATIONS, 'checksum/mq-secret')),
    AllowedChange(frozenset(TEST_PODS), ('spec', 'containers', 0, 'command', 2),
                  ('curl --silent ', 'curl --silent --fail ')),
)
# The gateway hashes its configuration with the header of the global values, which did not hold it before.
GATEWAY_CHECKSUM = AllowedChange(frozenset({('Deployment', 'api-gateway-deployment')}),
                                 (*POD_ANNOTATIONS, 'checksum/config'))

KEYCLOAK = {'global': {'keycloak': {'enabled': True, 'clientSecret': 'kc-secret'}, 'hostName': 'ilm.example.com'}}
MCP = {'global': {'mcp': {'enabled': True, 'clientSecret': 'mcp-secret'}}}
EXTERNAL_MESSAGING = {
    'messaging': {'external': {'enabled': True, 'host': 'broker.example.com', 'amqp': {'port': 5671}},
                  'username': 'u', 'password': 'p'},
    'global': {'messaging': {'coreUsername': 'cu', 'corePassword': 'cp', 'provisionerUsername': 'pu',
                             'provisionerPassword': 'pp', 'proxyUsername': 'xu', 'proxyPassword': 'xp'}},
}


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
        'name': {'nameOverride': 'custom-core'},
        'empty name': {'nameOverride': ''},
        'name without a value': {'nameOverride': None},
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
    return {'no values': '', **files, **changed}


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


def allowed_changes(values):
    """The changes that values in the old layout may cause."""
    header_moves = values.get('auth', {}).get('header', {}).get('certificate')
    return (*ALLOWED_CHANGES, GATEWAY_CHECKSUM) if header_moves else ALLOWED_CHANGES


def unexpected_changes(before, after, allowed=ALLOWED_CHANGES):
    for key in sorted(before.keys() & after.keys()):
        for path, old, new in differences(before[key], after[key]):
            if not any(change.covers(key, path, old, new) for change in allowed):
                yield f'{"/".join(key)} {".".join(map(str, path))}: {str(old)[:200]!r} -> {str(new)[:200]!r}'


class CoreChartMoveTest(unittest.TestCase):
    maxDiff = None

    def test_converted_values_render_the_same_objects(self):
        for name, text in old_values().items():
            with self.subTest(values=name):
                values = yaml.safe_load(text) or {}
                before = by_name(render_commit(BASELINE_COMMIT, values))
                after = by_name(render('ilm', yaml.safe_load(convert(text)) or {}))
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

    def test_version_labels_may_change_on_objects_of_core_only(self):
        old, new = ({'metadata': {'labels': {'helm.sh/chart': chart}}} for chart in ('ilm-1', 'core-1'))
        self.assertEqual([], self.changes('Service', 'core-service', old, new))
        self.assertEqual(1, len(self.changes('Service', 'auth-service', old, new)))

    def test_a_field_that_may_change_may_not_come_or_go(self):
        label = {'metadata': {'labels': {'helm.sh/chart': 'core-1'}}}
        checksum = {'spec': {'template': {'metadata': {'annotations': {'checksum/mq-secret': 'a'}}}}}
        for kind, name, there, gone in (
                ('Service', 'core-service', label, {'metadata': {'labels': {}}}),
                ('Deployment', 'core-deployment', checksum, {'spec': {'template': {'metadata': {'annotations': {}}}}})):
            with self.subTest(name=name):
                self.assertEqual(1, len(self.changes(kind, name, there, gone)))
                self.assertEqual(1, len(self.changes(kind, name, gone, there)))

    def test_selectors_and_pod_labels_may_not_change(self):
        old, new = ({'spec': {'selector': {'matchLabels': {'app.kubernetes.io/version': version}},
                              'template': {'metadata': {'labels': {'helm.sh/chart': version}}}}}
                    for version in ('1', '2'))
        self.assertEqual(2, len(self.changes('Deployment', 'core-deployment', old, new)))

    def test_only_the_expected_text_may_change_in_the_test_pod(self):
        name = 'czertainly-develop-platform-core-test-connection'
        pods = [{'spec': {'containers': [{'command': ['sh', '-c', command]}]}}
                for command in ('curl --silent core', 'curl --silent --fail core', 'curl --silent --fail auth')]
        self.assertEqual([], self.changes('Pod', name, pods[0], pods[1]))
        self.assertEqual(1, len(self.changes('Pod', name, pods[0], pods[2])))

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
