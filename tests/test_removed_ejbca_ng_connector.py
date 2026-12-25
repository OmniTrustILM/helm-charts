"""The ILM chart refuses values that still enable the removed EJBCA NG connector."""
import unittest

from helm_render import render, synthetic_values


class RemovedEjbcaNgConnector(unittest.TestCase):
    def test_enabled_connector_stops_with_the_upgrade_note(self):
        values = synthetic_values('ilm')
        values['ejbcaNgConnector'] = {'enabled': True}
        with self.assertRaisesRegex(AssertionError, r'upgrading\.md#ejbca-ng-connector-removed'):
            render('ilm', values)

    def test_values_left_from_an_earlier_release_are_accepted(self):
        for left in ({'enabled': False, 'image': {'tag': '1.13.1'}}, {}, None):
            with self.subTest(ejbcaNgConnector=left):
                values = synthetic_values('ilm')
                values['ejbcaNgConnector'] = left
                self.assertNotIn('ejbca', str(render('ilm', values)))


if __name__ == '__main__':
    unittest.main()
