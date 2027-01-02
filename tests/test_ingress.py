"""Render the Ingress: its class, its annotations and the settings without which the chart stops."""
import unittest

from helm_render import render
from test_value_checks import ValueChecksTest, rendered, values_with
from values_converter import KEYS

FORMER_DEFAULTS = {entry['key']: entry['value'] for entry in KEYS['former_defaults']}
NGINX_ANNOTATIONS = FORMER_DEFAULTS['ingress.annotations']
CLASS_ANNOTATION = 'kubernetes.io/ingress.class'
EXTERNAL = {'ingress.enabled': True, 'ingress.certificate.source': 'external'}


def ingresses(settings):
    return [obj for obj in render('ilm', values_with(settings)) if obj['kind'] == 'Ingress']


def nginx_annotations(ingress):
    return {key for key in ingress['metadata'].get('annotations') or {} if key.startswith('nginx.')}


class IngressTest(unittest.TestCase):
    def ingress(self, settings):
        found = ingresses({**EXTERNAL, **settings})
        self.assertEqual(1, len(found))
        return found[0]

    def test_class_is_a_field_and_no_annotation_is_added(self):
        ingress = self.ingress({'ingress.class': 'traefik'})
        self.assertEqual('traefik', ingress['spec']['ingressClassName'])
        self.assertFalse(ingress['metadata'].get('annotations'))

    def test_certificate_issuer_stays_an_annotation(self):
        ingress = self.ingress({'ingress.class': 'traefik', 'ingress.certificate.source': 'internal'})
        self.assertEqual({'cert-manager.io/issuer', 'cert-manager.io/issuer-kind'},
                         ingress['metadata']['annotations'].keys())

    def test_former_defaults_render_as_before(self):
        ingress = self.ingress({'ingress.class': 'nginx', 'ingress.annotations': NGINX_ANNOTATIONS})
        self.assertEqual({**NGINX_ANNOTATIONS, 'nginx.ingress.kubernetes.io/auth-tls-secret':
                          'czertainly-develop/trusted-certificates'}, ingress['metadata']['annotations'])

    def test_annotation_without_a_value_is_left_out(self):
        left_out = 'nginx.ingress.kubernetes.io/proxy-buffer-size'
        for value in ('', None, '{{ "" }}'):
            with self.subTest(value=value):
                ingress = self.ingress({'ingress.class': 'nginx',
                                        'ingress.annotations': {**NGINX_ANNOTATIONS, left_out: value}})
                self.assertEqual(NGINX_ANNOTATIONS.keys() - {left_out}, nginx_annotations(ingress))

    def test_name_and_host_are_the_ones_of_the_platform(self):
        ingress = self.ingress({'ingress.class': 'traefik', 'core.fullnameOverride': 'own-name'})
        self.assertEqual('own-name', ingress['metadata']['name'])
        self.assertEqual([['ilm.example.invalid']], [entry['hosts'] for entry in ingress['spec']['tls']])
        self.assertEqual(['ilm.example.invalid'], [rule['host'] for rule in ingress['spec']['rules']])

    def test_ingress_is_off_by_default(self):
        self.assertEqual([], ingresses({}))
        self.assertEqual([], ingresses({'ingress.class': 'nginx'}))


class IngressChecksTest(ValueChecksTest):
    def test_class_is_required(self):
        for value in ('', None):
            with self.subTest(value=value):
                self.assert_refused({**EXTERNAL, 'ingress.class': value}, 'requires ingress.class',
                                    f'was {FORMER_DEFAULTS["ingress.class"]}', KEYS['converter'], KEYS['note'])

    def test_host_name_is_required(self):
        for value in ('', None):
            with self.subTest(value=value):
                self.assert_refused({**EXTERNAL, 'ingress.class': 'traefik', 'global.hostName': value,
                                     'global.keycloak.enabled': False},
                                    'ingress.enabled (true) requires a host name: set global.hostName')

    def test_nginx_needs_a_decision_on_each_former_annotation(self):
        lines = [f'    {key}: "{value}"\n' for key, value in NGINX_ANNOTATIONS.items()]
        self.assertEqual(6, len(lines))
        for annotations in ({'own/annotation': 'x'}, {}, None):
            with self.subTest(annotations=annotations):
                self.assert_refused({**EXTERNAL, 'ingress.class': 'nginx', 'ingress.annotations': annotations},
                                    'ingress.annotations', *lines, KEYS['converter'], KEYS['note'])

    def test_message_lists_only_the_missing_annotations(self):
        missing, *present = NGINX_ANNOTATIONS
        with self.assertRaises(AssertionError) as caught:
            rendered({**EXTERNAL, 'ingress.class': 'nginx',
                      'ingress.annotations': {key: NGINX_ANNOTATIONS[key] for key in present}})
        self.assertIn(missing, str(caught.exception))
        for key in present:
            self.assertNotIn(key, str(caught.exception))


if __name__ == '__main__':
    unittest.main()
