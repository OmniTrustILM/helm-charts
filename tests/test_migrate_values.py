"""The converter for values files from before Core had its own chart."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import textwrap
import unittest
from unittest import mock

import yaml

from helm_render import ROOT, commit_charts
from test_core_chart_move import BASELINE_COMMIT
from values_converter import KEYS, convert, migrate_values

OLD_LAYOUT = ROOT / 'tests' / 'values' / 'old-layout-values.yaml'
FORMER_ANNOTATIONS = next(entry['value'] for entry in KEYS['former_defaults'] if entry['key'] == 'ingress.annotations')
AUTOSCALING_REASON = ('no template read it; autoscaling.enabled only leaves the replicas to an autoscaler of your own')


def run(*arguments):
    """Run the script and return its exit code, output and messages."""
    output, messages = io.StringIO(), io.StringIO()
    with mock.patch('sys.argv', ['migrate-values.py', *map(str, arguments)]), \
            redirect_stdout(output), redirect_stderr(messages):
        try:
            code = migrate_values.main()
        except SystemExit as error:
            code = error.code
    return code, output.getvalue(), messages.getvalue()


class ConverterTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='ilm-migrate-values-')
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / 'values.yaml'

    def run_on(self, text, *options):
        self.file.write_bytes(textwrap.dedent(text).encode())
        return run(*options, self.file)

    def assert_converted(self, old, new):
        """Convert the old text into exactly the new one, which a second run leaves alone."""
        code, output, _ = self.run_on(old)
        self.assertEqual((0, textwrap.dedent(new)), (code, output))
        self.assertEqual((0, output), self.run_on(output)[:2])


class ValuesFilesTest(ConverterTest):
    def old_files(self):
        files = sorted((commit_charts(BASELINE_COMMIT) / 'ilm' / 'ci').glob('*.yaml'))
        self.assertTrue(files)
        return [*files, OLD_LAYOUT]

    def test_every_old_file_converts_and_a_second_run_changes_nothing(self):
        for file in self.old_files():
            with self.subTest(file=file.name):
                self.assertEqual(1, run('--check', file)[0])
                code, converted, _ = run(file)
                self.assertEqual(0, code)
                self.assertEqual((0, converted), self.run_on(converted)[:2])
                self.assertEqual((0, '', ''), run('--check', self.file))

    def test_values_are_at_their_new_place(self):
        old = yaml.safe_load(OLD_LAYOUT.read_text())
        new = yaml.safe_load(convert(OLD_LAYOUT.read_text()))
        for removed in ('autoscaling', 'tags'):
            del old[removed]
        del old['feAdministrator']['autoscaling']
        self.assertEqual({'image': old['image'], 'additionalEnv': old['additionalEnv'], **old.pop('core'),
                          'platform': {'provisioningRabbitMq': {'securityEnabled': True}}}, new.pop('core'))
        self.assertEqual({'rabbitMq': {'enabled': True}}, new['global'].pop('provisioning'))
        for moved in ('image', 'additionalEnv'):
            del old[moved]
        del old['provisioningRabbitMq']['enabled']
        old['global']['hostName'] = 'ilm.local'
        old['ingress'].update({'class': 'nginx', 'annotations': FORMER_ANNOTATIONS})
        self.assertEqual(old, new)


class LayoutTest(ConverterTest):
    def test_comments_and_key_order_survive(self):
        self.assert_converted('''\
            # Values of the test platform

            # Core
            image:  # pinned
              tag: "2.21.0"   # as released
              # digest: sha256:0

            # Authentication
            authService:
              image: {tag: x}

            # More logs
            logging:
              level: DEBUG

            # Provisioning
            provisioningRabbitMq:
              # needed for proxies
              enabled: true
              image:
                tag: y

            # The way out
            registerConnectors: false
            # end
            ''', '''\
            # Values of the test platform

            core:
              # Core
              image:  # pinned
                tag: "2.21.0"   # as released
                # digest: sha256:0

              # More logs
              logging:
                level: DEBUG

            # Authentication
            authService:
              image: {tag: x}

            global:
              provisioning:
                rabbitMq:
                  # needed for proxies
                  enabled: true
            # Provisioning
            provisioningRabbitMq:
              image:
                tag: y

            # The way out
            registerConnectors: false
            # end
            ''')

    def test_comments_of_a_map_that_goes_away_stay_with_the_value(self):
        self.assert_converted('''\
            auth:
              # set by the ingress
              header:
                certificate: X-Foo
            ''', '''\
            global:
              auth:
                header:
                  # set by the ingress
                  certificate: X-Foo
            ''')

    def test_text_blocks_keep_their_content(self):
        self.assert_converted('''\
            trusted:
                certificates: |
                    # not a comment
                      indented

                    last
            ''', '''\
            core:
              trusted:
                  certificates: |
                      # not a comment
                        indented

                      last
            ''')

    def test_blank_lines_of_a_text_that_keeps_them_stay_behind_it(self):
        code, output, _ = self.run_on('''\
            additionalEnv:
              variables: |+
                abc

            image:
              tag: x
            ''')
        self.assertEqual(0, code)
        self.assertEqual({'core': {'additionalEnv': {'variables': 'abc\n\n'}, 'image': {'tag': 'x'}}},
                         yaml.safe_load(output))
        self.assertEqual((0, output), self.run_on(output)[:2])

    def test_document_end_marker_stays_at_the_end(self):
        self.assert_converted('''\
            image:
              tag: x
            ... # the end
            ''', '''\
            core:
              image:
                tag: x
            ... # the end
            ''')

    def test_flow_style_is_opened_where_a_key_leaves_it(self):
        self.assert_converted('''\
            global: {}
            provisioningRabbitMq: {enabled: true, replicaCount: 2}
            ''', '''\
            global:
              provisioning:
                rabbitMq:
                  enabled: true
            provisioningRabbitMq:
              replicaCount: 2
            ''')

    def test_empty_map_takes_a_value(self):
        for empty in ('', ' {}', ' null'):
            with self.subTest(empty=empty):
                self.assertEqual('core:\n  image: x\n', convert(f'core:{empty}\nimage: x\n'))

    def test_json_file(self):
        self.assert_converted('{"image": {"tag": "x"}}', '''\
            core:
              "image":
                "tag": "x"
            ''')

    def test_anchors_stay_defined(self):
        self.assert_converted('''\
            image: &image
              tag: x
            authService:
              image: *image
            ''', '''\
            core:
              image: &image
                tag: x
            authService:
              image: *image
            ''')

    def test_shared_maps_move_as_a_whole(self):
        self.assert_converted('''\
            x-image: &image
              pullPolicy: Always
            image:
              <<: *image
              tag: x
            logging: &logging
              level: INFO
            podLabels:
              a: &label b
              c: *label
            authService:
              logging: *logging
              image: *image
            ''', '''\
            x-image: &image
              pullPolicy: Always
            core:
              image:
                <<: *image
                tag: x
              logging: &logging
                level: INFO
              podLabels:
                a: &label b
                c: *label
            authService:
              logging: *logging
              image: *image
            ''')

    def test_unchanged_file_comes_out_byte_for_byte(self):
        for text in ('', '# nothing\n', 'core:\r\n    image: { tag:  x }\r\n', 'registerConnectors: false'):
            with self.subTest(text=text):
                self.assertEqual((0, text), self.run_on(text)[:2])


class RulesTest(ConverterTest):
    def test_value_at_the_new_place_wins(self):
        old = '''\
            image:
              tag: old
              pullPolicy: Always
            core:
              image:
                tag: new
            '''
        self.assert_converted(old, '''\
            core:
              image:
                tag: new
                pullPolicy: Always
            ''')
        self.assertIn('image.tag dropped, core.image.tag is set already', self.run_on(old)[2])

    def test_empty_value_at_the_new_place_does_not_win(self):
        self.assert_converted('''\
            global:
              hostName: ilm.example.com
              auth:
                header:
                  certificate: ""
            auth:
              header:
                certificate: X-Foo
            ''', '''\
            global:
              hostName: ilm.example.com
              auth:
                header:
                  certificate: X-Foo
            ''')

    def test_keys_with_dots_are_merged(self):
        self.assert_converted('''\
            podAnnotations:
              example.com/a: "1"
            core:
              podAnnotations:
                example.com/b: "2"
            ''', '''\
            core:
              podAnnotations:
                example.com/b: "2"
                example.com/a: "1"
            ''')

    def test_a_row_can_rename_the_key(self):
        keys = {'moved': [{'old': 'size', 'new': 'core.width'}], 'removed': [], 'paired': [], 'former_defaults': []}
        converter = migrate_values.Converter('# in pixels\nsize: 3\n', keys)
        self.assertEqual('core:\n  # in pixels\n  width: 3\n', ''.join(converter.file.lines))

    def test_empty_name_moves(self):
        for empty, name in (('""', ''), ('', None), ('null', None)):
            with self.subTest(empty=empty):
                self.assertEqual({'core': {'nameOverride': name}},
                                 yaml.safe_load(convert(f'nameOverride: {empty}\n')))

    def test_global_host_name_wins(self):
        old = 'hostName: a\nglobal:\n  hostName: b\n'
        self.assert_converted(old, 'global:\n  hostName: b\n')
        code, output, _ = self.run_on(old, '--check')
        self.assertEqual((1, 'hostName moved to global.hostName\n'
                             'hostName dropped, global.hostName is set already\n'), (code, output))

    def test_host_name_with_an_anchor(self):
        for old, new in (
                ('x-host: &host a\nhostName: *host\n', 'x-host: &host a\nglobal:\n  hostName: *host\n'),
                ('hostName: &host a\nmcpServer:\n  hostName: *host\n',
                 'global:\n  hostName: &host a\nmcpServer:\n  hostName: *host\n')):
            with self.subTest(old=old):
                self.assert_converted(old, new)
                self.assertEqual((1, 'hostName moved to global.hostName\n', ''), self.run_on(old, '--check'))

    def test_paired_values_are_copied(self):
        for pair in KEYS['paired']:
            with self.subTest(value=pair['value']):
                nested = 'other'
                for key in reversed(pair['value'].split('.')):
                    nested = {key: nested}
                new = yaml.safe_load(convert(yaml.safe_dump(nested)))
                for path in pair.values():
                    self.assertEqual('other', migrate_values.ValuesFile(yaml.safe_dump(new)).get(path.split('.')))

    def test_existing_copy_is_kept(self):
        text = 'authService:\n  service:\n    port: 1\ncore:\n  platform:\n    authService:\n      port: 2\n'
        self.assertEqual(text, convert(text))

    def test_every_removed_key_is_dropped_with_a_message(self):
        for entry in KEYS['removed']:
            with self.subTest(key=entry['old']):
                values = {'enabled': True}
                for key in reversed(entry['old'].split('.')):
                    values = {key: values}
                code, output, messages = self.run_on(yaml.safe_dump(values) + 'registerConnectors: false\n')
                self.assertEqual((0, 'registerConnectors: false\n'), (code, output))
                self.assertIn(f'{entry["old"]} dropped: {entry["reason"]}', messages)
        self.assertIn('utilsService', [entry['old'] for entry in KEYS['removed']])

    def test_unread_autoscaling_keys_do_not_move_with_the_others(self):
        old = 'autoscaling:\n  enabled: true\n  minReplicas: 2\n  maxReplicas: 5\n'
        self.assert_converted(old, 'core:\n  autoscaling:\n    enabled: true\n    maxReplicas: 5\n')
        messages = self.run_on(old)[2]
        self.assertIn('autoscaling moved to core.autoscaling\n', messages)
        self.assertIn('core.autoscaling.minReplicas dropped: ', messages)

    def test_map_with_nothing_but_unread_keys_goes_away(self):
        self.assert_converted('autoscaling:\n  minReplicas: 2\nregisterConnectors: false\n', 'registerConnectors: false\n')

    def test_dependency_tags_are_dropped(self):
        self.assert_converted('tags:\n  opa: false\nregisterConnectors: false\n', 'registerConnectors: false\n')

    def test_placement_of_the_jobs_is_kept(self):
        text = 'nodeSelector:\n  disktype: ssd\ntolerations: []\naffinity: {}\n'
        self.assert_converted(text, text)

    def test_ingress_gets_its_former_defaults(self):
        self.assert_converted('''\
            ingress:
              enabled: true

            registerConnectors: false
            ''', '''\
            global:
              hostName: ilm.local
            ingress:
              enabled: true
              class: nginx
              annotations:
                nginx.ingress.kubernetes.io/backend-protocol: HTTP
                nginx.ingress.kubernetes.io/auth-tls-verify-client: optional
                nginx.ingress.kubernetes.io/auth-tls-secret: '{{ .Release.Namespace }}/trusted-certificates'
                nginx.ingress.kubernetes.io/auth-tls-verify-depth: '3'
                nginx.ingress.kubernetes.io/auth-tls-pass-certificate-to-upstream: 'true'
                nginx.ingress.kubernetes.io/proxy-buffer-size: 256k

            registerConnectors: false
            ''')

    def test_host_name_gets_its_former_default_in_every_style(self):
        ingress = {'enabled': True, 'class': 'nginx', 'annotations': FORMER_ANNOTATIONS}
        for text in ('# The platform\n---\n# The way in\ningress: %s\n',
                     '{\n  "registerConnectors": false,\n  "ingress": %s\n}\n', '{"global": {}, "ingress": %s}\n',
                     'global:\ningress: %s\n', 'global: {}\ningress: %s\n', 'ingress: %s\nglobal:\n  replicaCount: 2\n'):
            with self.subTest(text=text):
                old = text % json.dumps(ingress)
                code, output, messages = self.run_on(old, '--check')
                self.assertEqual((1, 'global.hostName set to its former default\n', ''), (code, output, messages))
                expected = yaml.safe_load(old)
                expected['global'] = {**(expected.get('global') or {}), 'hostName': 'ilm.local'}
                self.assertEqual(expected, yaml.safe_load(convert(old)))

    def test_ingress_keeps_its_own_class_and_annotations(self):
        depth = 'nginx.ingress.kubernetes.io/auth-tls-verify-depth'
        for own in ({depth: '5'}, {depth: ''}, {depth: None}, {'own/annotation': 'x'}, {}):
            with self.subTest(annotations=own):
                old = {'ingress': {'enabled': True, 'class': 'nginx-internal', 'annotations': own}}
                new = yaml.safe_load(convert(yaml.safe_dump(old)))
                self.assertEqual({'enabled': True, 'class': 'nginx-internal',
                                  'annotations': {**FORMER_ANNOTATIONS, **own}}, new['ingress'])

    def test_null_took_the_defaults_away_and_is_kept(self):
        text = 'global:\n  hostName: a\ningress:\n  enabled: true\n  class:\n  annotations:\n'
        self.assertEqual(text, convert(text))

    def test_host_name_that_is_no_text_is_left_for_the_chart_to_refuse(self):
        new = yaml.safe_load(convert('hostName: a\nglobal:\n  hostName: false\ningress:\n  enabled: true\n'))
        self.assertEqual({'hostName': False}, new['global'])

    def test_ingress_is_on_with_a_text(self):
        for text in ('"no"', '&on "no"', 'nO', 'oFF'):
            with self.subTest(text=text):
                new = yaml.safe_load(convert(f'ingress:\n  enabled: {text}\n'))
                self.assertEqual({'hostName': 'ilm.local'}, new['global'])

    def test_empty_host_name_gets_its_former_default(self):
        for empty in ('""', 'null', ''):
            with self.subTest(empty=empty):
                text = f'global:\n  replicaCount: 2\n  hostName: {empty}\ningress:\n  enabled: true\n'
                new = yaml.safe_load(convert(text))
                self.assertEqual({'replicaCount': 2, 'hostName': 'ilm.local'}, new['global'])
        ingress = f'ingress: {json.dumps({"enabled": True, "class": "nginx", "annotations": FORMER_ANNOTATIONS})}\n'
        self.assert_converted('# The platform\nglobal:\n  # The address\n  hostName: ""\n\nimage: {}\n' + ingress,
                              '# The platform\nglobal:\n  # The address\n  hostName: ilm.local\n\ncore:\n  image: {}\n' + ingress)

    def test_ingress_that_is_not_on_is_not_changed(self):
        for text in ('ingress:\n  enabled: false\n', 'ingress:\n  enabled: ""\n', 'ingress:\n  enabled:\n',
                     *(f'ingress:\n  enabled: {off}\n' for off in ('n', 'N', 'no', 'No', 'NO', 'off', 'Off', 'OFF')),
                     'x-off: &off no\ningress:\n  enabled: *off\n', 'ingress:\n  enabled: &off no\n',
                      'ingress:\n  class: traefik\n', 'ingress:\n', 'registerConnectors: false\n'):
            with self.subTest(text=text):
                self.assertEqual((0, '', ''), self.run_on(text, '--check'))
                self.assertEqual(text, convert(text))

    def test_templates_that_read_values_give_a_warning(self):
        code, output, messages = self.run_on('''\
            core: {demo: {enabled: true}}
            additionalEnv:
              variables:
                - name: HOST
                  value: "{{ .Values.hostName }}"
                - name: RELEASE
                  value: "{{ .Release.Name }}"
            ingress:
              host: "{{ .Values.image.tag }}"
            ''')
        self.assertEqual(0, code)
        self.assertIn('{{ .Values.hostName }}', output)
        warnings = [line for line in messages.splitlines() if line.startswith('WARNING')]
        self.assertEqual(2, len(warnings))
        self.assertIn('core.additionalEnv.variables[0].value', warnings[0])
        self.assertIn('ingress.host', warnings[1])


class CertificateWarningsTest(ConverterTest):
    TRUSTED = 'WARNING: no trusted certificate is set'
    ADMINISTRATOR = 'WARNING: no certificate of the administrator is set'

    def assert_warnings(self, values, *expected):
        code, _, messages = self.run_on(yaml.safe_dump(values))
        self.assertEqual(0, code)
        for warning in (self.TRUSTED, self.ADMINISTRATOR):
            (self.assertIn if warning in expected else self.assertNotIn)(warning, messages)
        self.assertEqual(bool(expected), 'core.demo.enabled' in messages)

    def test_missing_certificates_give_a_warning(self):
        both = (self.TRUSTED, self.ADMINISTRATOR)
        for values in ({}, {'trusted': {'certificates': ''}, 'registerAdmin': {'admin': {'certificate': ''}}},
                       {'global': None}, {'core': {'demo': {'enabled': False}}}):
            with self.subTest(values=values):
                self.assert_warnings(values, *both)
        self.assert_warnings({'global': {'trusted': {'certificates': 'x'}}}, self.ADMINISTRATOR)
        self.assert_warnings({'trusted': {'certificates': 'x'}}, self.ADMINISTRATOR)
        self.assert_warnings({'registerAdmin': {'admin': {'certificate': 'x'}}}, self.TRUSTED)

    def test_an_administrator_without_need_of_a_certificate_gives_no_warning(self):
        for administrator in ({'source': 'generated'}, {'enabled': False}):
            with self.subTest(registerAdmin=administrator):
                self.assert_warnings({'trusted': {'certificates': 'x'}, 'registerAdmin': administrator})

    def test_demo_gives_no_warning(self):
        self.assert_warnings({'core': {'demo': {'enabled': True}}})


class CommandLineTest(ConverterTest):
    def test_check_lists_the_old_keys_and_writes_nothing(self):
        old = 'image:\n  tag: x\nutilsService: {}\n'
        code, output, messages = self.run_on(old, '--check')
        self.assertEqual((1, ''), (code, messages))
        self.assertIn('image moved to core.image\n', output)
        self.assertIn('utilsService dropped', output)
        self.assertEqual(old, self.file.read_text())

    def test_check_lists_a_missing_copy_of_a_value_that_is_set_in_two_places(self):
        code, output, _ = self.run_on('authService:\n  service:\n    port: 8080\n', '--check')
        self.assertEqual(1, code)
        self.assertEqual('authService.service.port copied to core.platform.authService.port, both have to be set\n', output)

    def test_check_lists_the_former_defaults_that_the_file_needs(self):
        code, output, _ = self.run_on('ingress:\n  enabled: true\n', '--check')
        self.assertEqual(1, code)
        self.assertEqual(['global.hostName set to its former default', 'ingress.class set to its former default',
                          'ingress.annotations set to its former default'], output.splitlines())
        code, output, _ = self.run_on('global: {hostName: x}\ningress: {enabled: true, class: nginx, annotations: {a: b}}\n',
                                      '--check')
        self.assertEqual(1, code)
        self.assertEqual([f'ingress.annotations.{key} set to its former default' for key in FORMER_ANNOTATIONS],
                         output.splitlines())

    def test_new_paths(self):
        expected = {
            'image.tag': 'core.image.tag',
            'auth.header.certificate': 'global.auth.header.certificate',
            'additionalEnv.variables[0].value': 'core.additionalEnv.variables[0].value',
            'auth': 'auth, but move auth.header.certificate to global.auth.header.certificate',
            'nameOverride': 'core.nameOverride',
            'hostName': 'global.hostName',
            'authService.service.port': 'authService.service.port and core.platform.authService.port',
            'httpProxy': 'removed: no template read it; the proxy is set with global.httpProxy',
            'nodeSelector': 'nodeSelector',
            'autoscaling.maxReplicas': 'core.autoscaling.maxReplicas',
            'autoscaling.minReplicas': f'removed: {AUTOSCALING_REASON}',
            'apiGateway.autoscaling.maxReplicas': f'removed: {AUTOSCALING_REASON}',
            'authService.image.tag': 'authService.image.tag',
            'imagePullSecrets': 'imagePullSecrets',
        }
        code, output, _ = run('--paths', ','.join(expected))
        self.assertEqual(0, code)
        self.assertEqual([f'{old} -> {new}' for old, new in expected.items()], output.splitlines())

    def test_wrong_arguments(self):
        for arguments in ((), ('--check',), ('--paths', 'image', self.file), ('--check', '--paths', 'image')):
            with self.subTest(arguments=arguments):
                self.assertEqual(2, run(*arguments)[0])

    def test_missing_file(self):
        code, output, messages = run(self.file)
        self.assertEqual((2, ''), (code, output))
        self.assertIn('No such file', messages)

    def test_maps_that_share_values_are_not_edited(self):
        settings = 'x-settings: &settings\n  enabled: false\n  replicaCount: 2\n'
        merge = 'line {}) holds a merge key (<<)'
        shared = 'line {}) is shared'
        cases = {
            f'{settings}provisioningRabbitMq:\n  enabled: true\n  <<: *settings\n  image: {{}}\n':
                f'provisioningRabbitMq ({merge.format(4)}',
            f'{settings}provisioningRabbitMq: {{<<: *settings, enabled: true}}\n':
                f'provisioningRabbitMq ({merge.format(4)}',
            'x-other: &other {a: 1}\n<<: *other\nimage: {}\n': f'the top level ({merge.format(1)}',
            f'{settings}image:\n  tag: x\ncore:\n  <<: *settings\n': f'core ({merge.format(6)}',
            'provisioningRabbitMq: &settings\n  enabled: false\n  replicaCount: 1\n'
            'commonCredentialProvider: *settings\n': f'provisioningRabbitMq ({shared.format(1)}',
            'image: {tag: x}\nprovisioningRabbitMq: &settings {enabled: false}\nother:\n  <<: *settings\n':
                f'provisioningRabbitMq ({shared.format(2)}',
            'auth:\n  header: &header\n    certificate: a\n    b: c\nother: [*header]\n':
                f'auth.header ({shared.format(2)}',
            'image: &image\n  tag: x\ncore:\n  image:\n    digest: y\nother: *image\n': f'image ({shared.format(1)}',
            'x-host: &host {hostName: a}\n<<: *host\n': 'hostName comes from a YAML anchor',
            'nameOverride: x\ncore: &core\n  image: {}\nother: *core\n': f'core ({shared.format(2)}',
            'image: {}\ncore: &empty\nother: *empty\n': f'core ({shared.format(2)}',
        }
        for text, message in cases.items():
            for options in ((), ('--check',)):
                with self.subTest(text=text, options=options):
                    code, output, messages = self.run_on(text, *options)
                    self.assertEqual((2, ''), (code, output))
                    self.assertIn(message, messages)

    def test_shared_map_that_loses_a_key_after_its_move_is_not_edited(self):
        old = ('autoscaling: &limits\n  enabled: true\n  minReplicas: 3\n'
               'networkDiscoveryProvider:\n  autoscaling: *limits\n')
        code, output, messages = self.run_on(old)
        self.assertEqual((2, ''), (code, output))
        self.assertIn('autoscaling (line 1) is shared', messages)

    def test_old_key_that_is_left_is_an_error(self):
        keys = {'moved': [{'old': 'b', 'new': 'c'}, {'old': 'a', 'new': 'b'}], 'removed': [], 'paired': [], 'former_defaults': []}
        with self.assertRaisesRegex(migrate_values.ConversionError, 'b is still in the result'):
            migrate_values.Converter('b: 1\na: 2\n', keys)

    def test_parse_errors_show_the_position_and_no_text_of_the_file(self):
        cases = {
            'database:\n  password: hidden1\n  password: "hidden2"\n': 'found duplicate key … (line 3, column 3)',
            'database:\n  password: *hidden\n': 'found undefined alias … (line 2, column 13)',
            'database:\n  password: hidden: hidden\n': 'mapping values are not allowed here (line 2, column 19)',
            'password: "\\qhidden"\n': 'found unknown escape character … (line 1, column 13)',
            'password: hidden\n---\nhidden: x\n': 'but found another document (line 2, column 1)',
            'password: !!int hidden\n': 'a value does not fit its YAML type',
        }
        for text, message in cases.items():
            with self.subTest(text=text):
                code, output, messages = self.run_on(text, '--check')
                self.assertEqual((2, ''), (code, output))
                self.assertIn(message, messages)
                self.assertNotIn('hidden', messages)

    def test_files_that_cannot_be_converted(self):
        cases = {
            'image: [': 'while parsing',
            '- image\n': 'does not hold a map',
            # The line that ends the document cannot be a part of a text.
            'core: "a\n...\nb"\nimage: {}\n': 'found unexpected document separator',
            'core: text\nimage: {}\n': 'core is not a map',
            'x-on: &on\n  enabled: true\nprovisioningRabbitMq:\n  <<: *on\n': 'comes from a YAML anchor',
            'x-on: &on\n  enabled: true\nprovisioningRabbitMq: *on\n': 'comes from a YAML anchor',
            'image: {}\nx-log: &log {level: INFO}\nlogging: *log\n': 'define the anchor at the top',
            'global: {}\nx-host: &host a\nhostName: *host\n': 'define the anchor at the top',
            'core:\n  a: 1\n\n\nimage: {}\nadditionalEnv:\n  variables: |+\n    abc\n\nx-last: 1\n':
                'additionalEnv would change its value at core.additionalEnv',
        }
        for text, message in cases.items():
            for options in ((), ('--check',)):
                with self.subTest(text=text, options=options):
                    code, output, messages = self.run_on(text, *options)
                    self.assertEqual((2, ''), (code, output))
                    self.assertIn(message, messages)


if __name__ == '__main__':
    unittest.main()
