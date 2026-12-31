"""Render the ConfigMap and Secret names of the environment sources."""
import unittest

from helm_render import object_by_name, render, synthetic_values


class EnvironmentSourcesTest(unittest.TestCase):
    def test_names_that_yaml_reads_as_other_types_stay_strings(self):
        values = synthetic_values('ilm')
        values['core']['additionalEnv'] = {'configMaps': ['123'], 'secrets': ['true']}
        pod = object_by_name(render('ilm', values), 'Deployment', 'core-deployment')['spec']['template']['spec']
        sources = next(container for container in pod['containers'] if container['name'] == 'core').get('envFrom', [])
        self.assertIn({'configMapRef': {'name': '123'}}, sources)
        self.assertIn({'secretRef': {'name': 'true'}}, sources)


if __name__ == '__main__':
    unittest.main()
