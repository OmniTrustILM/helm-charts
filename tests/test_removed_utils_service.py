"""Values left from the removed Utils Service: the chart ignores the global one and refuses the block of the service."""
import unittest

from helm_render import render, synthetic_values
from test_est_route import kong_config


class RemovedUtilsService(unittest.TestCase):
    def test_global_switch_left_from_an_earlier_release_deploys_nothing(self):
        values = synthetic_values('ilm')
        values['global']['utils'] = {'enabled': True}
        objects = render('ilm', values)

        names = [obj['metadata']['name'] for obj in objects]
        self.assertEqual([name for name in names if name.startswith('utils-service')], [])
        paths = [path for service in kong_config(objects)['services']
                 for route in service['routes'] for path in route['paths']]
        self.assertNotIn('/utils', paths)

    def test_block_of_the_service_stops_with_the_reason(self):
        values = synthetic_values('ilm')
        values['utilsService'] = {'nameOverride': 'utils-service', 'image': {'tag': '1.0.2'}}
        with self.assertRaisesRegex(AssertionError, 'utilsService: removed, Utils Service is no longer part of ILM'):
            render('ilm', values, skip_schema=True)


if __name__ == '__main__':
    unittest.main()
