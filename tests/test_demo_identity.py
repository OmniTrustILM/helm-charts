"""The test CA and the test administrator are in use only with core.demo.enabled."""
import base64
import unittest

from helm_render import ROOT, object_by_name, render
from test_value_checks import values_with

TRUST = 'global.trusted.certificates'
CORE_TRUST = 'core.trusted.certificates'
ADMINISTRATOR = 'core.registerAdmin.admin.certificate'
OFF = {'core.demo.enabled': False, 'core.registerAdmin.enabled': True}
DEMO = {'core.demo.enabled': True, 'core.registerAdmin.enabled': True}


def test_certificate(name):
    """A certificate of this repository in PEM, without the text in front of it."""
    text = (ROOT / 'dummy-certificates' / 'certs' / name).read_text()
    return text[text.index('-----BEGIN'):]


TEST_CA = test_certificate('root-ca.cert.pem')
TEST_ADMINISTRATOR = test_certificate('admin.cert.pem')


class DemoIdentityTest(unittest.TestCase):
    def secrets(self, settings):
        """The trusted certificates and the certificate of the administrator in the rendered Secrets."""
        objects = render('ilm', values_with(settings))
        return tuple(base64.b64decode(object_by_name(objects, 'Secret', name)['data'][key]).decode()
                     for name, key in (('trusted-certificates', 'ca.crt'), ('admin-certificate-secret', 'tls.crt')))

    def assert_refused(self, settings, *texts):
        with self.assertRaises(AssertionError) as caught:
            render('ilm', values_with(settings))
        for text in (*texts, 'set core.demo.enabled to true'):
            self.assertIn(text, str(caught.exception))

    def test_demo_fills_what_is_empty(self):
        for settings, expected in (
                ({}, (TEST_CA, TEST_ADMINISTRATOR)),
                ({TRUST: 'own CA'}, ('own CA', TEST_ADMINISTRATOR)),
                ({CORE_TRUST: 'own CA'}, ('own CA', TEST_ADMINISTRATOR)),
                ({ADMINISTRATOR: 'own administrator'}, (TEST_CA, 'own administrator')),
                ({TRUST: TEST_CA, ADMINISTRATOR: TEST_ADMINISTRATOR}, (TEST_CA, TEST_ADMINISTRATOR))):
            with self.subTest(settings=list(settings)):
                self.assertEqual(expected, self.secrets({**DEMO, **settings}))

    def test_own_certificates_need_no_demo(self):
        for key in (TRUST, CORE_TRUST):
            with self.subTest(key=key):
                self.assertEqual(('own CA', 'own administrator'),
                                 self.secrets({**OFF, key: 'own CA', ADMINISTRATOR: 'own administrator'}))

    def test_demo_is_off_by_default(self):
        values = values_with({})
        del values['core']['demo']
        with self.assertRaisesRegex(AssertionError, f'Set {TRUST} or {CORE_TRUST} to '):
            render('ilm', values)

    def test_demo_switch_takes_no_text(self):
        # The check is for a user who skips the schema, so the schema must not answer in its place.
        with self.assertRaisesRegex(AssertionError, 'core.demo.enabled must be true or false'):
            render('ilm', values_with({'core.demo.enabled': 'false'}), skip_schema=True)

    def test_missing_certificates_are_refused(self):
        self.assert_refused(OFF, f'Set {TRUST} or {CORE_TRUST} to ')
        self.assert_refused({**OFF, TRUST: 'own CA'}, f'Set {ADMINISTRATOR} to ', 'core.registerAdmin.source to generated',
                            'core.registerAdmin.enabled to false')

    def test_test_certificates_are_refused(self):
        own = {**OFF, TRUST: 'own CA', ADMINISTRATOR: 'own administrator'}
        for key, certificate in ((TRUST, TEST_CA), (CORE_TRUST, TEST_CA), (ADMINISTRATOR, TEST_ADMINISTRATOR)):
            with self.subTest(key=key):
                self.assert_refused({**own, key: certificate}, f'{key} holds a test certificate')

    def test_test_certificates_of_a_component_are_refused(self):
        own = {**OFF, TRUST: 'own CA', ADMINISTRATOR: 'own administrator'}
        for key in ('authService.trusted.certificates', 'pyAdcsConnector.trusted.certificates'):
            with self.subTest(key=key):
                self.assert_refused({**own, key: f'own CA\n{TEST_CA}'}, f'{key} holds a test certificate')
        render('ilm', values_with({**DEMO, 'authService.trusted.certificates': TEST_CA}))


def reads(pod, secret):
    """Whether a container of the pod mounts the Secret or has an environment variable with its key ca.crt."""
    volumes = {volume['name'] for volume in pod.get('volumes') or []
               if (volume.get('secret') or {}).get('secretName') == secret}
    for container in (pod.get('initContainers') or []) + pod['containers']:
        if volumes & {mount['name'] for mount in container.get('volumeMounts') or []}:
            return True
        for entry in container.get('env') or []:
            if (entry.get('valueFrom') or {}).get('secretKeyRef') == {'name': secret, 'key': 'ca.crt'}:
                return True
    return False


class PlatformSecretTest(unittest.TestCase):
    """A component trusts what Core trusts, also when only the values of Core hold the certificates."""
    COMPONENTS = {**dict.fromkeys((f'{alias}.enabled' for alias in (
        'externalAuthorityProvider', 'timestampFormattingConnector')), True),
        'global.mcp.enabled': True, 'global.mcp.clientSecret': 'x'}

    def readers(self, settings, secret='trusted-certificates'):
        """The workloads whose pods read the Secret."""
        objects = render('ilm', values_with({**self.COMPONENTS, **settings}))
        return {obj['metadata']['name'] for obj in objects if obj['kind'] in ('Deployment', 'StatefulSet')
                and reads(obj['spec']['template']['spec'], secret)}

    def test_the_certificates_of_core_reach_the_readers_of_the_global_ones(self):
        expected = self.readers({TRUST: 'own CA'})
        self.assertLessEqual({'core-deployment', 'auth-deployment', 'keycloak-internal-deployment'}, expected)
        self.assertEqual(10, len(expected), expected)
        self.assertEqual(expected, self.readers({CORE_TRUST: 'own CA'}))
        self.assertEqual(expected, self.readers({}))

    def test_the_certificates_of_core_can_stay_with_core(self):
        self.assertEqual({'core-deployment'},
                         self.readers({CORE_TRUST: 'own CA', 'global.trusted.platformSecret': False}))

    def test_own_certificates_of_a_component_take_precedence(self):
        own = {'authService.trusted.certificates': 'own CA'}
        self.assertNotIn('auth-deployment', self.readers(own))
        self.assertEqual({'auth-deployment'}, self.readers(own, 'trusted-certificates-authservice'))


if __name__ == '__main__':
    unittest.main()
