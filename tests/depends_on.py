"""Check out the pull request of another repository that a pull request description names.

The description is untrusted: only a number is taken from it, and none of its text is printed.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys


def parse(body, repository):
    """The pull request number of the marker for the repository, or None without a marker."""
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
        raise ValueError('The repository must have the form <owner>/<repository>')
    name = re.escape(repository)
    accepted = re.compile(rf'\s*(?i:Depends-On):[ \t]+{name}#([0-9]{{1,7}})\s*', re.ASCII)
    similar = re.compile(rf'[\s>*_+#.)\-0-9]*Depends-On[*_\s]*:[*_\s]*(?:https://github\.com/)?{name}'
                         r'(?![0-9A-Za-z._-])', re.IGNORECASE)
    form = f'"Depends-On: {repository}#<number>" on a line of its own, with a number of 1 to 7 digits'
    numbers = []
    for line in re.split(r'\r\n|\r|\n', body or ''):
        if match := accepted.fullmatch(line):
            numbers.append(int(match[1]))
        elif similar.match(line):
            raise ValueError(f'The description has a malformed marker; the accepted form is {form}')
    if len(numbers) > 1:
        raise ValueError(f'The description has more than one marker; the accepted form is one {form}')
    return numbers[0] if numbers else None


def checkout(remote, number, directory):
    """Check out the head of a pull request into a new directory and return its commit id."""
    if Path(directory).exists():
        raise ValueError('The target directory exists already')
    git = ['git', '-C', str(directory)]
    subprocess.run(['git', 'init', '--quiet', str(directory)], check=True)
    subprocess.run([*git, 'fetch', '--quiet', '--depth', '1', remote, f'refs/pull/{int(number)}/head'], check=True)
    subprocess.run([*git, 'checkout', '--quiet', '--detach', 'FETCH_HEAD'], check=True)
    return subprocess.run([*git, 'rev-parse', 'HEAD'], check=True, capture_output=True, text=True).stdout.strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Check out the pull request named in PR_BODY.')
    parser.add_argument('repository', help='<owner>/<repository> of the pull request')
    parser.add_argument('directory', help='directory to create')
    parser.add_argument('--remote', help='URL or path to fetch from, by default the repository on GitHub')
    args = parser.parse_args(argv)
    try:
        number = parse(os.environ.get('PR_BODY'), args.repository)
        if number is None:
            print('no dependency')
            return 0
        commit = checkout(args.remote or f'https://github.com/{args.repository}.git', number, args.directory)
    except ValueError as error:
        print(f'::error::{error}')
        return 1
    except subprocess.CalledProcessError:
        print(f'::error::Cannot check out pull request #{number} of {args.repository}')
        return 1
    print(f'Depends-On: {args.repository}#{number}: {commit} in {args.directory}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
