"""Render the generated-administrator setup: the hook's own account and rights, and the trusted-certificates Secret."""
import base64
import unittest

from helm_render import object_by_name, render, synthetic_values

HOOK_ACCOUNT = 'ilm-register-admin-sa'
TRUSTED = '-----BEGIN CERTIFICATE-----\nSYNTHETIC\n-----END CERTIFICATE-----\n'


def values(source='generated', enabled=True, workload='Deployment'):
    result = synthetic_values('ilm')
    result['registerAdmin'] = {'enabled': enabled, 'source': source}
    result['workloadType'] = workload
    result['trusted'] = {'certificates': TRUSTED}
    return result


def named(objects, kind):
    return {obj['metadata']['name'] for obj in objects if obj['kind'] == kind}


class RegisterAdminTest(unittest.TestCase):
    def test_hook_runs_under_its_own_account(self):
        objects = render('ilm', values())
        hook = object_by_name(objects, 'Job', 'czertainly-develop-register-admin-job')
        self.assertEqual(hook['spec']['template']['spec']['serviceAccountName'], HOOK_ACCOUNT)
        self.assertIn(HOOK_ACCOUNT, named(objects, 'ServiceAccount'))
        binding = object_by_name(objects, 'RoleBinding', 'ilm-role-binding')
        self.assertEqual(binding['subjects'], [{'kind': 'ServiceAccount', 'name': HOOK_ACCOUNT}])

    def test_core_account_has_no_role(self):
        for setup in (values(), values(source='external'), values(enabled=False)):
            with self.subTest(registerAdmin=setup['registerAdmin']):
                objects = render('ilm', setup)
                core = object_by_name(objects, 'Deployment', 'core-deployment')
                account = core['spec']['template']['spec']['serviceAccountName']
                self.assertNotEqual(account, HOOK_ACCOUNT)
                self.assertFalse(any(subject['name'] == account
                                     for binding in objects if binding['kind'] == 'RoleBinding'
                                     for subject in binding['subjects']))

    def test_no_rights_without_the_hook(self):
        for setup in (values(source='external'), values(enabled=False)):
            with self.subTest(registerAdmin=setup['registerAdmin']):
                objects = render('ilm', setup)
                self.assertNotIn('ilm-role', named(objects, 'Role'))
                self.assertNotIn('ilm-role-binding', named(objects, 'RoleBinding'))
                self.assertNotIn(HOOK_ACCOUNT, named(objects, 'ServiceAccount'))

    def test_hook_may_restart_a_statefulset(self):
        objects = render('ilm', values(workload='StatefulSet'))
        hook = object_by_name(objects, 'Job', 'czertainly-develop-register-admin-job')
        self.assertIn('rollout restart statefulset/core', hook['spec']['template']['spec']['containers'][0]['command'][2])
        role = object_by_name(objects, 'Role', 'ilm-role')
        self.assertTrue(any('apps' in rule['apiGroups'] and 'statefulsets' in rule['resources']
                            and 'patch' in rule['verbs'] for rule in role['rules']))

    def test_hook_exports_the_pkcs12_without_the_fips_configuration(self):
        # The kubectl image's default OpenSSL configuration enables FIPS, which has no PKCS12KDF for the MAC.
        hook = object_by_name(render('ilm', values()), 'Job', 'czertainly-develop-register-admin-job')
        self.assertIn('OPENSSL_CONF=/dev/null openssl pkcs12 -export',
                      hook['spec']['template']['spec']['containers'][0]['command'][2])

    def test_trusted_certificates_render_the_values_without_a_cluster(self):
        # lookup finds no admin-ca-keypair here, as on install: the hook adds the administrator CA afterwards.
        secret = object_by_name(render('ilm', values()), 'Secret', 'trusted-certificates')
        self.assertEqual(base64.b64decode(secret['data']['ca.crt']).decode(), TRUSTED)


if __name__ == '__main__':
    unittest.main()
