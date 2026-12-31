"""The values files that the install test of the ILM chart uses."""
import unittest

import yaml

from helm_render import ROOT, lint, render
from test_migrate_values import run

FILES = sorted((ROOT / 'charts' / 'ilm' / 'ci').glob('*.yaml'))


class CiValuesTest(unittest.TestCase):
    def test_there_are_files(self):
        self.assertTrue(FILES)

    def test_no_file_has_an_old_key(self):
        for file in FILES:
            with self.subTest(file=file.name):
                self.assertEqual((0, '', ''), run('--check', file))

    def test_every_file_passes_lint(self):
        for file in FILES:
            with self.subTest(file=file.name):
                passed, output = lint('ilm', file)
                self.assertTrue(passed, output)

    def test_every_file_renders(self):
        for file in FILES:
            with self.subTest(file=file.name):
                self.assertTrue(render('ilm', yaml.safe_load(file.read_text())))


if __name__ == '__main__':
    unittest.main()
