"""Render the generated-administrator setup: the hook's own account and rights, and the trusted-certificates Secret."""
import base64
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml

from helm_render import HELM, ROOT, chart_path, object_by_name, render, synthetic_values

HOOK = 'czertainly-develop-register-admin-job'
HOOK_ACCOUNT = 'ilm-register-admin-sa'
TRUSTED = '-----BEGIN CERTIFICATE-----\nSYNTHETIC\n-----END CERTIFICATE-----\n'
ADMIN_CA = '-----BEGIN CERTIFICATE-----\nADMIN-CA\n-----END CERTIFICATE-----\n'
RENDERED = ('hooks/register-admin-job.yaml', 'trusted-certificates-secret.yaml')


def render_with_secrets(setup, secrets, *, upgrade):
    """Render the hook and the trusted-certificates Secret, answering lookup from `secrets` (name -> data).

    helm template has no cluster, so lookup returns nothing there: the templates are copied into a bare chart with each
    lookup of a Secret replaced by the Secret given here, or by nothing when it is absent.
    """
    with tempfile.TemporaryDirectory(prefix='ilm-lookup-') as tmp:
        chart = Path(tmp) / 'ilm'
        shutil.copytree(chart_path('chart-lib') / 'templates', chart / 'templates')
        shutil.copy(ROOT / 'charts' / 'ilm' / 'templates' / '_helpers.tpl', chart / 'templates')
        (chart / 'Chart.yaml').write_text('apiVersion: v2\nname: ilm\nversion: 0.0.0\n')
        # Only the named templates and the values of Core's chart, which the Secret takes its certificates from
        core = chart / 'charts' / 'core'
        (core / 'templates').mkdir(parents=True)
        for file in (chart_path('core') / 'templates').glob('_*.tpl'):
            shutil.copy(file, core / 'templates')
        shutil.copy(chart_path('core') / 'values.yaml', core)
        (core / 'Chart.yaml').write_text('apiVersion: v2\nname: core\nversion: 0.0.0\n')
        for name in RENDERED:
            source = (ROOT / 'charts' / 'ilm' / 'templates' / name).read_text()
            for secret in ('admin-ca-keypair', 'admin-secret'):
                data = ' '.join(f'"{key}" "{value}"' for key, value in secrets.get(secret, {}).items())
                answer = f'(dict "data" (dict {data}))' if secret in secrets else '(dict)'
                source = source.replace(f'(lookup "v1" "Secret" .Release.Namespace "{secret}")', answer)
            assert '(lookup ' not in source, f'{name} has a lookup this test does not answer'
            (chart / 'templates' / Path(name).name).write_text(source)
        inputs = chart / 'test-values.yaml'
        inputs.write_text(yaml.safe_dump(setup))
        command = [HELM, 'template', 'czertainly-develop', str(chart), '--namespace', 'czertainly-develop',
                   '-f', str(ROOT / 'charts' / 'ilm' / 'values.yaml'), '-f', str(inputs)]
        result = subprocess.run(command + (['--is-upgrade'] if upgrade else []), capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(result.stderr)
    return [obj for obj in yaml.safe_load_all(result.stdout) if obj]


def keypair(certificate=ADMIN_CA):
    return {'admin-ca-keypair': {'tls.crt': base64.b64encode(certificate.encode()).decode()}}


def trusted_certificates(objects):
    secret = object_by_name(objects, 'Secret', 'trusted-certificates')
    return base64.b64decode(secret['data']['ca.crt']).decode()


def hook_script(objects):
    return object_by_name(objects, 'Job', HOOK)['spec']['template']['spec']['containers'][0]['command'][2]


def values(source='generated', enabled=True, workload='Deployment'):
    result = synthetic_values('ilm')
    result['core'] = {'registerAdmin': {'enabled': enabled, 'source': source}, 'workloadType': workload,
                      'trusted': {'certificates': TRUSTED}, 'demo': {'enabled': True}}
    return result


def named(objects, kind):
    return {obj['metadata']['name'] for obj in objects if obj['kind'] == kind}


class RegisterAdminTest(unittest.TestCase):
    def test_hook_runs_under_its_own_account(self):
        objects = render('ilm', values())
        hook = object_by_name(objects, 'Job', HOOK)
        self.assertEqual(hook['spec']['template']['spec']['serviceAccountName'], HOOK_ACCOUNT)
        self.assertIn(HOOK_ACCOUNT, named(objects, 'ServiceAccount'))
        binding = object_by_name(objects, 'RoleBinding', 'ilm-role-binding')
        self.assertEqual(binding['subjects'], [{'kind': 'ServiceAccount', 'name': HOOK_ACCOUNT}])

    def test_core_account_has_no_role(self):
        for setup in (values(), values(source='external'), values(enabled=False)):
            with self.subTest(registerAdmin=setup['core']['registerAdmin']):
                objects = render('ilm', setup)
                core = object_by_name(objects, 'Deployment', 'core-deployment')
                account = core['spec']['template']['spec']['serviceAccountName']
                self.assertNotEqual(account, HOOK_ACCOUNT)
                self.assertFalse(any(subject['name'] == account
                                     for binding in objects if binding['kind'] == 'RoleBinding'
                                     for subject in binding['subjects']))

    def test_no_rights_without_the_hook(self):
        for setup in (values(source='external'), values(enabled=False)):
            with self.subTest(registerAdmin=setup['core']['registerAdmin']):
                objects = render('ilm', setup)
                self.assertNotIn('ilm-role', named(objects, 'Role'))
                self.assertNotIn('ilm-role-binding', named(objects, 'RoleBinding'))
                self.assertNotIn(HOOK_ACCOUNT, named(objects, 'ServiceAccount'))

    def test_hook_may_restart_a_statefulset(self):
        objects = render('ilm', values(workload='StatefulSet'))
        self.assertIn('rollout restart statefulset/core', hook_script(objects))
        role = object_by_name(objects, 'Role', 'ilm-role')
        rules = [rule for rule in role['rules'] if 'statefulsets' in rule['resources']]
        self.assertEqual(rules, [{'apiGroups': ['apps'], 'resources': ['statefulsets'], 'resourceNames': ['core'],
                                  'verbs': ['get', 'patch']}])

    def test_hook_exports_the_pkcs12_without_the_fips_configuration(self):
        # The kubectl image's default OpenSSL configuration enables FIPS, which has no PKCS12KDF for the MAC.
        self.assertIn('OPENSSL_CONF=/dev/null openssl pkcs12 -export', hook_script(render('ilm', values())))

    def test_hook_rebuilds_admin_secret_on_every_install(self):
        # admin-secret outlives an uninstall, and the reinstall can issue a new administrator certificate.
        for secrets in ({}, {'admin-secret': {'password': 'eA=='}}):
            with self.subTest(admin_secret=bool(secrets)):
                script = hook_script(render_with_secrets(values(), secrets, upgrade=False))
                lines = [line.strip() for line in script.strip().splitlines()]
                self.assertTrue(all(line.endswith('&&') for line in lines[:-1]), script)
                self.assertFalse(lines[-1].endswith('&&'), script)
                self.assertLess(script.index('pkcs12 -export'),
                                script.index('kubectl delete secret admin-secret --ignore-not-found'))
                self.assertLess(script.index('kubectl delete secret admin-secret --ignore-not-found'),
                                script.index('kubectl create secret generic admin-secret'))

    def test_hook_writes_the_admin_ca_before_the_trusted_certificates(self):
        script = hook_script(render('ilm', values()))
        self.assertLess(script.index('/opt/trusted-certs/cert-admin-ca.pem'),
                        script.index('/opt/ilm/trusted-certificates.pem'))

    def test_trusted_certificates_render_the_values_without_a_cluster(self):
        self.assertEqual(trusted_certificates(render('ilm', values())), TRUSTED)

    def test_upgrade_renders_the_bytes_the_hook_wrote(self):
        objects = render_with_secrets(values(), keypair(), upgrade=True)
        self.assertEqual(trusted_certificates(objects), ADMIN_CA + TRUSTED)

    def test_install_renders_the_values_over_a_leftover_keypair(self):
        # The hook adds the CA after install; rendering it as well would put it in the list twice.
        objects = render_with_secrets(values(), keypair(), upgrade=False)
        self.assertEqual(trusted_certificates(objects), TRUSTED)

    def test_upgrade_keeps_the_admin_ca_after_registration_is_disabled(self):
        # The documented adoption setting turns registration off; the administrator registered earlier still signs in.
        objects = render_with_secrets(values(enabled=False), keypair(), upgrade=True)
        self.assertEqual(trusted_certificates(objects), ADMIN_CA + TRUSTED)

    def test_no_admin_ca_with_an_external_certificate(self):
        objects = render_with_secrets(values(source='external'), keypair(), upgrade=True)
        self.assertEqual(trusted_certificates(objects), TRUSTED)


if __name__ == '__main__':
    unittest.main()
