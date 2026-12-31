"""The schema of the ILM chart, which Helm checks before it renders anything."""
from pathlib import Path
import tempfile
import unittest

import yaml

from helm_render import lint, render
from test_migrate_values import OLD_LAYOUT
from test_moved_keys import is_defined
from test_value_checks import values_with
from values_converter import KEYS
from values_schema import SCHEMA_FILE, schema_text


def refusal(path, text):
    """How Helm reports an old key."""
    return f"at '/{path.replace('.', '/')}': value must be '{text}, see {KEYS['note']}'"


class ValuesSchemaTest(unittest.TestCase):
    def assert_refused(self, settings, *texts):
        with self.assertRaises(AssertionError) as caught:
            render('ilm', values_with(settings))
        for text in texts:
            self.assertIn(text, str(caught.exception))

    def test_committed_schema_is_the_generated_one(self):
        self.assertEqual(schema_text(), SCHEMA_FILE.read_text(), 'Run python3 tests/values_schema.py')

    def test_every_moved_key_is_refused_with_its_new_place(self):
        for entry in KEYS['moved']:
            with self.subTest(key=entry['old']):
                self.assert_refused({entry['old']: 'x'}, refusal(entry['old'], f'moved to {entry["new"]}'))

    def test_every_removed_key_is_refused_with_the_reason(self):
        for entry in KEYS['removed']:
            with self.subTest(key=entry['old']):
                self.assert_refused({f'{entry["old"]}.enabled': True},
                                    refusal(entry['old'], f'removed, {entry["reason"]}'))

    def test_dependency_tags_are_refused(self):
        self.assert_refused({'tags': {'opa': False}}, "at '/tags': value must be 'removed, ")

    def test_lint_names_all_old_keys_of_a_file_in_one_error(self):
        old = yaml.safe_load(OLD_LAYOUT.read_text())
        expected = [refusal(entry['old'], f'moved to {entry["new"]}') for entry in KEYS['moved']
                    if is_defined(old, entry['old'].split('.'))]
        self.assertGreater(len(expected), 1)
        passed, output = lint('ilm', OLD_LAYOUT)
        self.assertFalse(passed)
        first_error = output.split('[ERROR]')[1]
        for text in expected:
            self.assertIn(text, first_error)

    def test_unknown_top_level_key_is_refused(self):
        self.assert_refused({'corre.image.tag': 'x'}, "additional properties 'corre' not allowed")

    def test_top_level_key_for_anchors_is_accepted(self):
        with tempfile.TemporaryDirectory(prefix='ilm-anchors-') as tmp:
            file = Path(tmp) / 'values.yaml'
            file.write_text('x-anchors:\n  image: &image {tag: x}\ncore:\n  image: *image\n')
            passed, output = lint('ilm', file)
        self.assertTrue(passed, output)

    def test_provisioning_switch_is_accepted_at_its_new_place(self):
        """Helm must not add the old key for the condition of the subchart."""
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                self.assertTrue(render('ilm', values_with({'global.provisioning.rabbitMq.enabled': enabled})))


if __name__ == '__main__':
    unittest.main()
