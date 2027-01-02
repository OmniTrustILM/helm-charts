"""The list of the values that changed their place."""
from collections import Counter
import re
import unittest

import yaml

from helm_render import chart_path, commit_charts
from test_core_chart_move import BASELINE_COMMIT


MISSING = object()


def value_at(values, path):
    for key in path:
        if not isinstance(values, dict) or key not in values:
            return MISSING
        values = values[key]
    return values


def is_defined(values, path):
    return value_at(values, path) is not MISSING


def leaves(values, path=()):
    """The path and the value of everything that is not a map with keys."""
    for key, value in values.items():
        if isinstance(value, dict) and value:
            yield from leaves(value, (*path, key))
        else:
            yield (*path, key), value


class MovedKeysTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chart = chart_path('ilm')
        cls.keys = yaml.safe_load((cls.chart / 'moved-keys.yaml').read_text())
        cls.old_paths = [entry['old'] for entry in cls.keys['moved'] + cls.keys['removed']]

    def test_no_path_is_listed_twice(self):
        paths = self.old_paths + [entry['new'] for entry in self.keys['moved']]
        paths += [pair[side] for pair in self.keys['paired'] for side in ('value', 'copy')]
        self.assertEqual([], [path for path, count in Counter(paths).items() if count > 1])

    def test_no_old_path_is_a_default_of_a_subchart(self):
        """Helm merges the defaults of a subchart into the values, so such a path would look like one the user set."""
        dependencies = yaml.safe_load((self.chart / 'Chart.yaml').read_text())['dependencies']
        for dependency in dependencies:
            values_file = self.chart / 'charts' / dependency['name'] / 'values.yaml'
            defaults = {dependency.get('alias', dependency['name']): yaml.safe_load(values_file.read_text())}
            with self.subTest(chart=dependency['name']):
                self.assertEqual([], [path for path in self.old_paths if is_defined(defaults, path.split('.'))])

    def test_every_unread_autoscaling_key_is_listed(self):
        """Only the switch is left in each chart; Core also reads the highest number of replicas."""
        aliases = {'core', 'apiGateway', 'feAdministrator', 'authService', 'authOpaPolicies', 'schedulerService',
                   'messagingService', 'provisioningRabbitMq', 'pgBouncer', 'keycloakInternal'}
        released = {'enabled', 'minReplicas', 'maxReplicas', 'targetCPUUtilizationPercentage'}
        dependencies = yaml.safe_load((self.chart / 'Chart.yaml').read_text())['dependencies']
        names = {dependency.get('alias', dependency['name']): dependency['name'] for dependency in dependencies}
        for alias in sorted(aliases):
            values_file = self.chart / 'charts' / names[alias] / 'values.yaml'
            autoscaling = yaml.safe_load(values_file.read_text())['autoscaling']
            with self.subTest(chart=alias):
                self.assertEqual({'enabled', 'maxReplicas'} if alias == 'core' else {'enabled'}, autoscaling.keys())
                listed = {path for path in self.old_paths if path.startswith(f'{alias}.autoscaling.')}
                self.assertEqual({f'{alias}.autoscaling.{key}' for key in released - autoscaling.keys()}, listed)

    def test_umbrella_defines_no_old_path(self):
        defaults = yaml.safe_load((self.chart / 'values.yaml').read_text())
        self.assertEqual([], [path for path in self.old_paths if is_defined(defaults, path.split('.'))])

    def test_former_defaults_are_empty_in_the_umbrella(self):
        """The converter and the check take a key that is there for a decision of the user."""
        defaults = yaml.safe_load((self.chart / 'values.yaml').read_text())
        for entry in self.keys['former_defaults']:
            with self.subTest(key=entry['key']):
                self.assertFalse(value_at(defaults, entry['key'].split('.')))
                self.assertIs(False, value_at(defaults, entry['when'].split('.')))
                self.assertNotIn(entry['key'], self.old_paths)

    def test_former_defaults_are_the_values_of_the_released_chart(self):
        released = yaml.safe_load((commit_charts(BASELINE_COMMIT) / 'ilm' / 'values.yaml').read_text())
        for entry in self.keys['former_defaults']:
            with self.subTest(key=entry['key']):
                self.assertEqual(value_at(released, entry.get('old', entry['key']).split('.')), entry['value'])

    def test_former_default_of_a_moved_key_names_its_old_place(self):
        moved = {entry['new']: entry['old'] for entry in self.keys['moved']}
        self.assertEqual({entry['key']: moved[entry['key']] for entry in self.keys['former_defaults']
                          if entry['key'] in moved},
                         {entry['key']: entry['old'] for entry in self.keys['former_defaults'] if 'old' in entry})

    def test_global_defaults_of_core_are_the_ones_of_the_umbrella(self):
        """A global default that only Core's chart has reaches the other charts once the user sets a key beside it."""
        umbrella, core = (yaml.safe_load((chart / 'values.yaml').read_text())['global']
                          for chart in (self.chart, self.chart / 'charts' / 'core'))
        self.assertTrue(core)
        self.assertEqual([], [path for path, value in leaves(core) if value_at(umbrella, path) != value])

    def test_no_helper_is_defined_in_two_charts(self):
        """Helm has one name space for all charts, so one of two definitions would win everywhere."""
        umbrella, core = ({name for file in (chart / 'templates').rglob('*') if file.is_file()
                           for name in re.findall(r'define "([^"]+)"', file.read_text())}
                          for chart in (self.chart, self.chart / 'charts' / 'core'))
        self.assertTrue(umbrella and core)
        self.assertEqual(set(), umbrella & core)


if __name__ == '__main__':
    unittest.main()
