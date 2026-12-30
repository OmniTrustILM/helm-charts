"""The marker of a pull request description that names a pull request of another repository."""
import contextlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import depends_on

REPOSITORY = 'OmniTrustILM/core'
MARKER = f'Depends-On: {REPOSITORY}'
MALFORMED = (
    'Depends-On: https://github.com/OmniTrustILM/core/pull/12',
    'Depends-On: https://github.com/OmniTrustILM/core#12',
    f'{MARKER}#12; rm -rf /',
    f'{MARKER}#12abc',
    f'{MARKER}#-12',
    f'{MARKER}#12345678',
    f'{MARKER}#',
    f'{MARKER}#\u0661\u0662',
    MARKER,
    f'Depends-On:{REPOSITORY}#12',
    f'Depends-On:\u00a0{REPOSITORY}#12',
    'Depends-On: omnitrustilm/CORE#12',
    f'**Depends-On:** {REPOSITORY}#12',
    f'- {MARKER}#12',
    f'1. {MARKER}#12',
    f'> {MARKER}#12',
)


class ParseTest(unittest.TestCase):
    def test_valid_marker(self):
        for body in (f'{MARKER}#12',
                     f'Summary\r\n\r\n{MARKER}#12\r\nMore text\r\n',
                     f'Summary\n  Depends-On: \t{REPOSITORY}#12  \nMore text',
                     f'depends-on: {REPOSITORY}#12',
                     f'Depends-On: OmniTrustILM/interfaces#5\n{MARKER}#12'):
            with self.subTest(body=body):
                self.assertEqual(depends_on.parse(body, REPOSITORY), 12)
        self.assertEqual(depends_on.parse(f'{MARKER}#1234567', REPOSITORY), 1234567)

    def test_no_marker(self):
        for body in (None, '', 'Summary\n\nMore text', f'The line {MARKER}#12 inside a sentence',
                     'Depends-On: OmniTrustILM/core-extra#1', 'Depends-On: OmniTrustILM/interfaces#5'):
            with self.subTest(body=body):
                self.assertIsNone(depends_on.parse(body, REPOSITORY))

    def test_malformed_marker(self):
        # The same message for every line shows that it has no text of the description.
        messages = set()
        for line in MALFORMED:
            with self.subTest(line=line):
                with self.assertRaises(ValueError) as caught:
                    depends_on.parse(f'Summary\r\n{line}\r\n', REPOSITORY)
                messages.add(str(caught.exception))
        self.assertEqual(len(messages), 1)
        self.assertIn(f'{MARKER}#<number>', messages.pop())

    def test_message_has_no_text_of_the_description(self):
        with self.assertRaises(ValueError) as caught:
            depends_on.parse(f'{MARKER}#12 ::warning::injected', REPOSITORY)
        self.assertNotIn('injected', str(caught.exception))

    def test_malformed_marker_next_to_a_valid_one(self):
        with self.assertRaises(ValueError):
            depends_on.parse(f'{MARKER}#12\n{MARKER}#12abc', REPOSITORY)

    def test_two_markers(self):
        with self.assertRaises(ValueError):
            depends_on.parse(f'{MARKER}#12\n{MARKER}#13', REPOSITORY)

    def test_invalid_repository(self):
        for repository in ('', 'core', 'a/b/c', 'OmniTrustILM/core;id', 'OmniTrustILM/core\n'):
            with self.subTest(repository=repository), self.assertRaises(ValueError):
                depends_on.parse('', repository)


class CheckoutTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='ilm-depends-on-')
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.target = root / 'target'
        self.bare = root / 'bare.git'
        source = root / 'source'
        self.git('init', '--quiet', '--bare', self.bare)
        self.git('init', '--quiet', source)
        (source / 'Chart.yaml').write_text('name: core\n')
        self.git('-C', source, 'add', 'Chart.yaml')
        self.git('-C', source, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '--quiet', '-m', 'Add chart')
        self.git('-C', source, 'push', '--quiet', self.bare, 'HEAD:refs/pull/1/head')
        self.commit = self.git('-C', source, 'rev-parse', 'HEAD')

    def git(self, *args):
        return subprocess.run(['git', *map(str, args)], check=True, capture_output=True, text=True).stdout.strip()

    def run_main(self, body):
        """The exit code and the standard output of the script for a description."""
        output = io.StringIO()
        with mock.patch.dict(os.environ), contextlib.redirect_stdout(output):
            os.environ.pop('PR_BODY', None)
            if body is not None:
                os.environ['PR_BODY'] = body
            code = depends_on.main([REPOSITORY, str(self.target), '--remote', str(self.bare)])
        return code, output.getvalue()

    def test_checks_out_the_pull_request(self):
        code, output = self.run_main(f'{MARKER}#1')
        self.assertEqual(code, 0)
        self.assertEqual(output, f'{MARKER}#1: {self.commit} in {self.target}\n')
        self.assertEqual((self.target / 'Chart.yaml').read_text(), 'name: core\n')

    def test_unknown_pull_request(self):
        code, output = self.run_main(f'{MARKER}#2')
        self.assertEqual(code, 1)
        self.assertIn('#2', output)

    def test_no_marker(self):
        for body in (None, '', 'Summary'):
            with self.subTest(body=body):
                self.assertEqual(self.run_main(body), (0, 'no dependency\n'))
                self.assertFalse(self.target.exists())

    def test_hostile_marker(self):
        code, output = self.run_main(f'{MARKER}#1; rm -rf /')
        self.assertEqual(code, 1)
        self.assertTrue(output.startswith('::error::'))
        self.assertNotIn('rm -rf', output)
        self.assertFalse(self.target.exists())

    def test_existing_directory(self):
        self.target.mkdir()
        code, output = self.run_main(f'{MARKER}#1')
        self.assertEqual(code, 1)
        self.assertTrue(output.startswith('::error::'))
        self.assertEqual(list(self.target.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
