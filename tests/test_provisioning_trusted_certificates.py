"""Render the Core deployment and check the platform trust switch; no cluster access is required."""
import unittest

from helm_render import render, synthetic_values

ENV = 'PROVISIONING_TRUSTED_CERTIFICATES_ENABLED'


def core_env(values):
    for obj in render('ilm', values):
        if obj['kind'] in ('Deployment', 'StatefulSet') and obj['metadata']['name'] in ('core', 'core-deployment'):
            containers = obj['spec']['template']['spec']['containers']
            return {item['name']: item.get('value') for item in next(c for c in containers if c['name'] == 'core')['env']}
    raise AssertionError('Core workload not rendered')


class PlatformTrustSwitchTest(unittest.TestCase):
    def test_renders_false_by_default(self):
        self.assertEqual(core_env(synthetic_values('ilm'))[ENV], 'false')

    def test_renders_true_when_enabled(self):
        values = synthetic_values('ilm')
        values['global']['provisioning'] = {'trustedCertificates': {'enabled': True}}
        self.assertEqual(core_env(values)[ENV], 'true')

    def test_renders_false_when_disabled_explicitly(self):
        values = synthetic_values('ilm')
        values['global']['provisioning'] = {'trustedCertificates': {'enabled': False}}
        self.assertEqual(core_env(values)[ENV], 'false')


    def test_renders_false_when_the_key_is_missing(self):
        # helm upgrade --reuse-values keeps the previous chart's defaults, which lack the key; null removes it the same way
        values = synthetic_values('ilm')
        values['global']['provisioning'] = {'trustedCertificates': None}
        self.assertEqual(core_env(values)[ENV], 'false')


if __name__ == '__main__':
    unittest.main()
