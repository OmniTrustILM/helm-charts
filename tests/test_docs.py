"""The upgrading note names every value that changed its place."""
import re
import unittest

from helm_render import ROOT
from values_converter import KEYS

NOTE = 'charts/ilm/docs/upgrading.md'


def anchor(heading):
    """The anchor that GitHub makes from a heading."""
    return re.sub(r'[^\w\- ]', '', heading.lower()).replace(' ', '-')


def section(text, wanted):
    """The text between the heading with the anchor and the next heading of its level or a higher one."""
    headings = [(match, len(match[1])) for match in re.finditer(r'^(#+) (.+)$', text, re.MULTILINE)]
    found = [index for index, (match, _) in enumerate(headings) if anchor(match[2]) == wanted]
    if len(found) != 1:
        raise AssertionError(f'{len(found)} headings have the anchor {wanted}')
    match, level = headings[found[0]]
    end = next((other.start() for other, other_level in headings[found[0] + 1:] if other_level <= level), len(text))
    return text[match.end():end]


def table(text):
    """The text in the second column by each key that the first column names."""
    rows = [line.strip('| ').split(' | ') for line in text.splitlines() if line.startswith('| `')]
    return {key: new for old, new in rows for key in re.findall(r'`([^`]+)`', old)}


class UpgradingNoteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        address, _, cls.fragment = KEYS['note'].partition('#')
        cls.address = address
        cls.rows = table(section((ROOT / NOTE).read_text(), cls.fragment))

    def test_address_is_the_one_of_the_note(self):
        self.assertTrue(self.address.endswith(f'/{NOTE}'), self.address)
        self.assertEqual('core-has-its-own-chart', self.fragment)

    def test_table_has_every_moved_value(self):
        for entry in KEYS['moved']:
            with self.subTest(old=entry['old']):
                new = self.rows.get(entry['old'], '')
                if entry['new'] == f'core.{entry["old"]}':
                    self.assertIn('The same key under `core`', new)
                else:
                    self.assertIn(f'`{entry["new"]}`', new)

    def test_table_has_every_removed_value(self):
        for entry in KEYS['removed']:
            with self.subTest(old=entry['old']):
                self.assertIn('Removed', self.rows.get(entry['old'], ''))

    def test_table_has_both_places_of_every_paired_value(self):
        for pair in KEYS['paired']:
            with self.subTest(value=pair['value']):
                self.assertIn(f'`{pair["copy"]}`', self.rows.get(pair['value'], ''))

    def test_table_has_no_other_value(self):
        listed = {entry['old'] for entry in KEYS['moved'] + KEYS['removed']} | {pair['value'] for pair in KEYS['paired']}
        self.assertEqual(set(), self.rows.keys() - listed)


if __name__ == '__main__':
    unittest.main()
