"""The layout of values.yaml of the ILM chart: a section for every component, and no name or host name at the top level."""
import unittest

import yaml

from helm_render import ROOT

CHART = ROOT / 'charts' / 'ilm'


class ValuesLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.values = yaml.safe_load((CHART / 'values.yaml').read_text())
        dependencies = yaml.safe_load((CHART / 'Chart.yaml').read_text())['dependencies']
        cls.components = {dependency.get('alias', dependency['name']) for dependency in dependencies} - {'chart-lib'}

    def test_every_component_has_a_section_that_starts_with_its_name(self):
        for component in sorted(self.components):
            with self.subTest(component=component):
                self.assertEqual('nameOverride', next(iter(self.values.get(component) or {}), None))

    def test_section_of_core_comes_first_and_holds_only_the_name(self):
        """A default of Core's chart that is repeated here would win over the one of Core's chart."""
        self.assertEqual('core', next(key for key in self.values if key in self.components))
        self.assertEqual({'nameOverride': 'platform-core'}, self.values['core'])

    def test_names_and_the_host_name_are_not_at_the_top_level(self):
        self.assertEqual(set(), {'nameOverride', 'fullnameOverride', 'hostName'} & self.values.keys())


if __name__ == '__main__':
    unittest.main()
