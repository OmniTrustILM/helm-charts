"""The upgrading note names every value that changed its place."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import re
import subprocess
import threading
import unittest

import yaml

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
        cls.text = section((ROOT / NOTE).read_text(), cls.fragment)
        cls.rows = table(cls.text)

    def test_address_is_the_one_of_the_note(self):
        self.assertTrue(self.address.endswith(f'/{NOTE}'), self.address)
        self.assertEqual('changed-values', self.fragment)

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

    def test_note_has_every_former_default(self):
        values = {}
        for entry in KEYS['former_defaults']:
            if 'old' in entry:
                # The key moved, so its row names the new place, and the text names the default.
                self.assertIn(f'`{entry["value"]}`', self.text)
                continue
            with self.subTest(key=entry['key']):
                self.assertIn('no default any more', self.rows.get(entry['key'], ''))
            block, key = entry['key'].split('.')
            values.setdefault(block, {})[key] = entry['value']
        examples = re.findall(r'^```yaml\n(.*?)^```', self.text, re.MULTILINE | re.DOTALL)
        self.assertIn(values, [yaml.safe_load(example) for example in examples])

    def test_table_has_no_other_value(self):
        listed = {entry['old'] for entry in KEYS['moved'] + KEYS['removed']} | {pair['value'] for pair in KEYS['paired']}
        listed |= {entry['key'] for entry in KEYS['former_defaults']}
        self.assertEqual(set(), self.rows.keys() - listed)


class DrainScriptTest(unittest.TestCase):
    """The script of the note that waits for empty queues, against a stand-in for RabbitMQ."""

    def drain(self, *answers):
        remaining = list(answers)

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                status, body = remaining.pop(0)
                self.send_response(status)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *_):
                pass

        server = HTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        blocks = re.findall(r'^```bash\n(#!/bin/bash\n.*?)^```', (ROOT / NOTE).read_text(), re.MULTILINE | re.DOTALL)
        script = next(block for block in blocks if 'queues to drain' in block)
        script = script.replace('localhost', '127.0.0.1').replace('15672', str(server.server_port)).replace(
            'sleep 5', 'sleep 0')
        result = subprocess.run(['bash', '-c', script], capture_output=True, text=True, timeout=20)
        self.assertEqual([], remaining)
        return result.returncode, 'Safe to upgrade' in result.stdout

    def test_waits_until_the_queue_is_empty(self):
        self.assertEqual((0, True), self.drain((200, '{"messages":2}'), (200, '{"messages":0}')))

    def test_stops_when_the_number_of_messages_is_unknown(self):
        for answer in ((401, '{"error":"not_authorized"}'), (404, '{"error":"Object Not Found"}'), (500, ''),
                       (200, '{}')):
            with self.subTest(answer=answer):
                self.assertEqual((1, False), self.drain(answer))


if __name__ == '__main__':
    unittest.main()
