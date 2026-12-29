"""The ILM chart ignores values left from the removed Utils Service."""
import unittest

from helm_render import render, synthetic_values
from test_est_route import kong_config


class RemovedUtilsService(unittest.TestCase):
    def test_values_left_from_an_earlier_release_deploy_nothing(self):
        values = synthetic_values('ilm')
        values['global']['utils'] = {'enabled': True}
        values['utilsService'] = {'nameOverride': 'utils-service', 'image': {'tag': '1.0.2'}}
        objects = render('ilm', values)

        names = [obj['metadata']['name'] for obj in objects]
        self.assertEqual([name for name in names if name.startswith('utils-service')], [])
        paths = [path for service in kong_config(objects)['services']
                 for route in service['routes'] for path in route['paths']]
        self.assertNotIn('/utils', paths)


if __name__ == '__main__':
    unittest.main()
