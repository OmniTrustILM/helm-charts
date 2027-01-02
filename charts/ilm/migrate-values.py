#!/usr/bin/env python3
"""Convert a values file of the ILM chart to the layout in which Core has its own chart.

  migrate-values.py old.yaml > new.yaml        convert; what was changed and what to check goes to stderr
  migrate-values.py --check values.yaml        list what a conversion would change; exit 1 when there is anything
  migrate-values.py --paths image.tag,opa      print the new path of --set arguments, which no file holds

The keys come from moved-keys.yaml beside this script. Needs Python 3.9 or later with the package ruamel.yaml.
"""
import argparse
from collections import Counter
from io import StringIO
from itertools import chain
from pathlib import Path
import re
import sys

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.composer import ComposerError
from ruamel.yaml.error import MarkedYAMLError, YAMLError
from ruamel.yaml.nodes import MappingNode, SequenceNode
from ruamel.yaml.scalarstring import PlainScalarString

KEYS_FILE = Path(__file__).resolve().parent / 'moved-keys.yaml'
MERGE_TAG = 'tag:yaml.org,2002:merge'
MISSING = object()
INDENT = 2


class ConversionError(Exception):
    """The file cannot be converted without help from the user."""


def round_trip_yaml():
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = sys.maxsize
    # A moved entry is in the file twice for a moment, with its anchor.
    yaml.composer.warn_double_anchors = False
    return yaml


def dump(value):
    stream = StringIO()
    round_trip_yaml().dump(value, stream)
    return stream.getvalue().splitlines(keepends=True)


def split_path(path):
    return tuple(path.split('.'))


def column(line):
    return len(line) - len(line.lstrip(' '))


def is_blank(line):
    return not line.strip()


def is_comment(line):
    return line.lstrip(' ').startswith('#')


def split_gap(lines):
    """Split off the blank lines at the end."""
    end = len(lines)
    while end and is_blank(lines[end - 1]):
        end -= 1
    return lines[:end], lines[end:]


def indent(lines, width):
    """Shift the lines so that the first key is at the given column."""
    shift = width - column(lines[0])
    return [line if is_blank(line) else ' ' * (column(line) + shift) + line.lstrip(' ') for line in lines]


def set_block_style(node):
    if isinstance(node, (CommentedMap, CommentedSeq)):
        node.fa.set_block_style()
        for child in node.values() if isinstance(node, CommentedMap) else node:
            set_block_style(child)


class SharedValues:
    """The maps of the original text that share values with another place, through an alias or a merge key.

    An edit of such a map would change the other place too, or leave the merge key at the wrong one.
    """

    def __init__(self, text):
        self.root = round_trip_yaml().compose(text)
        self.uses = Counter()
        self._count(self.root)

    def _count(self, node):
        """Count how often each node is used: an alias is the same node as its anchor."""
        self.uses[id(node)] += 1
        if self.uses[id(node)] > 1:
            return
        if isinstance(node, MappingNode):
            children = chain.from_iterable(node.value)
        else:
            children = node.value if isinstance(node, SequenceNode) else ()
        for child in children:
            self._count(child)

    def check_edit(self, path):
        """Fail when a map on the way to the path shares values."""
        node = self.root
        self._check(node, 'the top level', 1)
        for depth, key in enumerate(path[:-1], start=1):
            entries = node.value if isinstance(node, MappingNode) else ()
            key_node, node = next((entry for entry in entries if entry[0].value == key), (None, None))
            if node is None:
                return
            self._check(node, '.'.join(path[:depth]), key_node.start_mark.line + 1)

    def _check(self, node, name, line):
        if self.uses[id(node)] > 1:
            raise ConversionError(f'{name} (line {line}) is shared: its value comes from a YAML anchor that is used '
                                  'more than once; write the value out in each place and try again')
        if isinstance(node, MappingNode) and any(key.tag == MERGE_TAG for key, _ in node.value):
            raise ConversionError(f'{name} (line {line}) holds a merge key (<<), so a part of it comes from a YAML '
                                  'anchor; write the values out and try again')


class ValuesFile:
    """The lines of a values file, edited by the path of a value.

    A YAML library ties a comment to the value before it, so a comment would move with the wrong key. Moving the lines
    keeps every comment, and everything that is not moved stays as it was written.
    """

    def __init__(self, text):
        self.lines = text.splitlines(keepends=True)
        if self.lines and not self.lines[-1].endswith('\n'):
            self.lines[-1] += '\n'
        self._parse()
        self.shared = SharedValues(text)

    def _parse(self):
        values = round_trip_yaml().load(''.join(self.lines))
        self.values = CommentedMap() if values is None else values
        if not isinstance(self.values, CommentedMap):
            raise ConversionError('the file does not hold a map of values')

    def _edit(self, start, end, lines):
        self.lines[start:end] = lines
        try:
            self._parse()
        except ComposerError as error:
            raise ConversionError(f'{error.problem} after the move; define the anchor at the top of the file '
                                  'and try again') from error

    def get(self, path):
        node = self.values
        for key in path:
            if not isinstance(node, dict) or key not in node:
                return MISSING
            node = node[key]
        return node

    def _key_positions(self, path):
        """The line and column of each key that is written in the map itself."""
        return self.get(path).lc.data or {}

    def _key_line(self, path):
        """The line of the key, which has to be written inside the map that the path names."""
        *parent, key = path
        position = self._key_positions(parent).get(key)
        start, end = self._span(parent) if parent else (0, self._document_end())
        if position is None or not start <= position[0] < end:
            raise ConversionError(f'{".".join(path)} comes from a YAML anchor; write the value out and try again')
        return position[0]

    def _span(self, path):
        """The first and the last line (exclusive) of an entry, with the comment above it and the blank lines below."""
        key_line = self._key_line(path)
        width = column(self.lines[key_line])
        start = self._comment_start(key_line, width)
        return start, self._entry_end(path, key_line, width)

    def _comment_start(self, key_line, width):
        start = key_line
        while start and is_comment(self.lines[start - 1]) and column(self.lines[start - 1]) == width:
            start -= 1
        return start

    def _entry_end(self, path, key_line, width):
        *parent, _ = path
        following = [line for line, *_ in self._key_positions(parent).values() if line > key_line]
        if following:
            end = self._comment_start(min(following), width)
        elif parent:
            end = self._span(parent)[1]
            while is_blank(self.lines[end - 1]):
                end -= 1
        else:
            end = self._document_end()
        # A comment further out than the entry belongs to what follows.
        for position in range(end - 1, key_line, -1):
            line = self.lines[position]
            if is_comment(line) and column(line) <= width:
                end = position
            elif not is_blank(line):
                break
        return end

    def _document_end(self):
        """The line of the marker that ends the document (...), which stays where it is, or the end of the file."""
        markers = (number for number, line in enumerate(self.lines) if line.split('#')[0].rstrip() == '...')
        return next(markers, len(self.lines))

    def _open(self, path):
        """Prepare an edit at the path: write a map on the way to it in block style, so that each of its keys has its
        own line."""
        self.shared.check_edit(path)
        for depth in range(len(path)):
            node = self.get(path[:depth])
            if node is None or (isinstance(node, CommentedMap) and (node.fa.flow_style() or not node)):
                set_block_style(node)
                self.replace(path[:depth], node)

    def replace(self, path, value):
        """Write another value at the path; without a value or with an empty map only the key is written."""
        if not path:
            self._edit(0, self._document_end(), dump(value))
            return
        key_line = self._key_line(path)
        end = self._span(path)[1]
        while is_blank(self.lines[end - 1]) or is_comment(self.lines[end - 1]):
            end -= 1
        width = column(self.lines[key_line])
        lines = dump({path[-1]: value}) if value else [f'{path[-1]}:\n']
        self._edit(key_line, end, indent(lines, width))

    def overwrite(self, path, value):
        """Give an entry of the file another value."""
        self._open(path)
        self.replace(path, value)

    def _outermost(self, path):
        """The path of the highest map that holds nothing but the entry, or of the entry itself."""
        while len(path) > 1 and len(self.get(path[:-1])) == 1:
            path = path[:-1]
        return path

    def read(self, path):
        """The lines of an entry, after the comments of the maps that go away with it."""
        self._open(path)
        start, end = self._span(path)
        outer_start, outer_end = self._span(self._outermost(path))
        entry = self.lines[start:end]
        around = self.lines[outer_start:start] + self.lines[end:outer_end]
        return [' ' * column(entry[0]) + line.lstrip(' ') for line in around if is_comment(line)] + entry

    def remove(self, path):
        """Remove an entry with the maps that it leaves empty."""
        self._open(path)
        self._edit(*self._span(self._outermost(path)), [])

    def root_line(self, path):
        """The line where the top-level entry of the path starts."""
        return self._span(path[:1])[0]

    def insert(self, path, entry, neighbor):
        """Add an entry at the end of its map. A new top-level map starts above the top-level entry of the neighbor."""
        self._open(path)
        depth = len(path) - 1
        while depth and self.get(path[:depth]) is MISSING:
            depth -= 1
        entry, gap = split_gap(entry)
        for key in reversed(path[depth:-1]):
            entry = [f'{key}:\n'] + indent(entry, INDENT)
        entry = indent(entry, self._child_column(path[:depth]))
        if not depth:
            root_line = self.root_line(neighbor)
            self._edit(root_line, root_line, entry + gap)
            return
        start, end = self._span(path[:depth])
        container, container_gap = split_gap(self.lines[start:end])
        before, lines = self.get(path[:depth]), list(self.lines)
        self._edit(start, end, container + gap + entry + (container_gap or gap))
        if isinstance(before, dict) and any(self.get((*path[:depth], key)) != value for key, value in before.items()):
            # The blank lines are the end of a text that keeps them (|+), so they stay behind it.
            self.lines = lines
            self._edit(start, end, container + container_gap + entry + gap)

    def _child_column(self, path):
        if not path:
            return 0
        node = self.get(path)
        if node is None:
            return column(self.lines[self._key_line(path)]) + INDENT
        if not isinstance(node, CommentedMap):
            raise ConversionError(f'{".".join(path)} is not a map')
        return column(self.lines[self._key_line((*path, next(iter(node))))])


def is_off(value):
    """Whether the value is a word without quotes that Helm reads as false, as YAML 1.1 does, and this parser as text."""
    return type(value) in (str, PlainScalarString) and value in ('n', 'N', 'no', 'No', 'NO', 'off', 'Off', 'OFF')


def rename(entry, key):
    """Give the entry, which can start with comments, another key."""
    position = next(number for number, line in enumerate(entry) if not is_comment(line))
    line = entry[position]
    value = line[line.index(':'):]
    return [*entry[:position], ' ' * column(line) + key + value, *entry[position + 1:]]


class Converter:
    """Converts the text of a values file; the result is in `file`, and `changes` says what was done."""

    def __init__(self, text, keys):
        self.file = ValuesFile(text)
        self.changes = []
        self._check_removals_after_moves(keys)
        present = [entry for entry in keys['moved'] if self.file.get(split_path(entry['old'])) is not MISSING]
        for entry in sorted(present, key=lambda entry: self.file.root_line(split_path(entry['old']))):
            self._move_key(entry['old'], entry['new'])
        for entry in keys['removed']:
            self._remove_key(entry['old'], entry['reason'])
        for pair in keys['paired']:
            self._copy_key(pair['value'], pair['copy'])
        for default in keys['former_defaults']:
            switch = self.file.get(split_path(default['when']))
            if switch is not MISSING and switch and not is_off(switch):
                self._set_default(split_path(default['key']), default['value'], split_path(default['when']),
                                  over_empty='old' in default)
        self._check_result(keys)

    def _check_removals_after_moves(self, keys):
        """Check the maps that move and then lose a key. The information about shared maps has the old paths only."""
        for removed in keys['removed']:
            for moved in keys['moved']:
                if is_under(removed['old'], moved['new']):
                    path = split_path(moved['old'] + removed['old'][len(moved['new']):])
                    if self.file.get(path) is not MISSING:
                        self.file.shared.check_edit(path)

    def _check_result(self, keys):
        left = [entry['old'] for entry in keys['moved'] + keys['removed']
                if self.file.get(split_path(entry['old'])) is not MISSING]
        if left:
            raise ConversionError(f'{", ".join(left)} is still in the result; move it by hand')

    def _move_key(self, old, new):
        self.changes.append(f'{old} moved to {new}')
        self._move(split_path(old), split_path(new))

    def _move(self, old, new):
        """Move an entry. Where both places have a value, the one at the new place stays."""
        value, present = self.file.get(old), self.file.get(new)
        if value and isinstance(value, dict) and present and isinstance(present, dict):
            for key in value:
                self._move((*old, key), (*new, key))
            return
        if present is not MISSING and present is not None and present not in ('', {}):
            self.file.remove(old)
            self.changes.append(f'{".".join(old)} dropped, {".".join(new)} is set already')
            return
        if present is not MISSING:
            self.file.remove(new)
        # Inserted before the removal, so that an anchor in the entry is defined all the time.
        entry = self.file.read(old)
        if old[-1] != new[-1]:
            entry = rename(entry, new[-1])
        self.file.insert(new, entry, old)
        self.file.remove(old)
        if self.file.get(new) != value:
            raise ConversionError(f'{".".join(old)} would change its value at {".".join(new)}; move it by hand')

    def _remove_key(self, old, reason):
        if self.file.get(split_path(old)) is not MISSING:
            self.file.remove(split_path(old))
            self.changes.append(f'{old} dropped: {reason}')

    def _copy_key(self, source, copy):
        value = self.file.get(split_path(source))
        if value is not MISSING and self.file.get(split_path(copy)) is MISSING:
            path = split_path(copy)
            self.file.insert(path, dump({path[-1]: value}), split_path(source))
            self.changes.append(f'{source} copied to {copy}, both have to be set')

    def _set_default(self, path, default, switch, over_empty=False):
        """Write a former default where the file has no value. Null took the default away, so it stays, unless the
        default was at another key: then it applied to an empty value too."""
        present = self.file.get(path)
        if present is MISSING or (over_empty and present in ('', None)):
            if present is MISSING:
                self.file.insert(path, dump({path[-1]: default}), switch)
            else:
                self.file.overwrite(path, default)
            self.changes.append(f'{".".join(path)} set to its former default')
        elif isinstance(present, dict) and isinstance(default, dict):
            for key, value in default.items():
                self._set_default((*path, key), value, switch)


def template_warnings(node, path=''):
    """A warning for every text that a chart renders as a template and that reads values."""
    if isinstance(node, dict):
        children = [(f'{path}.{key}' if path else str(key), value) for key, value in node.items()]
    elif isinstance(node, list):
        children = [(f'{path}[{index}]', value) for index, value in enumerate(node)]
    else:
        if isinstance(node, str) and '{{' in node and '.Values' in node:
            scope = ("it is rendered with the values of Core's chart now" if path.startswith('core.')
                     else 'a value that it reads may have moved')
            yield f'{path} holds a template that refers to .Values; check it by hand, {scope}'
        return
    for child_path, value in children:
        yield from template_warnings(value, child_path)


def certificate_warnings(values):
    """A warning for each certificate that the file lacks and that had a test certificate as its default."""
    def get(path):
        node = values
        for key in split_path(path):
            node = node.get(key) if isinstance(node, dict) else None
        return node

    if get('core.demo.enabled'):
        return
    hint = 'the test certificate is no longer the default; for a demo, set core.demo.enabled to true'
    if not get('global.trusted.certificates') and not get('core.trusted.certificates'):
        yield (f'no trusted certificate is set in this file; the chart needs global.trusted.certificates or '
               f'core.trusted.certificates, {hint}')
    administrator = 'core.registerAdmin'
    if (get(f'{administrator}.enabled') is not False and get(f'{administrator}.source') in (None, 'external')
            and not get(f'{administrator}.admin.certificate')):
        yield (f'no certificate of the administrator is set in this file; the chart needs {administrator}.admin.certificate, '
               f'{administrator}.source: generated or {administrator}.enabled: false, {hint}')


def is_under(path, prefix):
    return path == prefix or path.startswith((f'{prefix}.', f'{prefix}['))


def new_path(path, keys):
    """Where a value of the old layout is now, for a path at, below or above an old key."""
    moved = next((entry for entry in keys['moved'] if is_under(path, entry['old'])), None)
    # A part of a moved map can be removed, and its row has the new path.
    target = moved['new'] + path[len(moved['old']):] if moved else path
    for entry in keys['removed']:
        if is_under(target, entry['old']):
            return f'removed: {entry["reason"]}'
    if moved:
        return target
    below = [f'{entry["old"]} to {entry["new"]}' for entry in keys['moved'] if entry['old'].startswith(f'{path}.')]
    if below:
        return f'{path}, but move {", ".join(below)}'
    copies = [pair['copy'] for pair in keys['paired'] if is_under(path, pair['value'])]
    return ' and '.join([path, *copies])


def describe(error):
    """The message of an error. YAML errors quote the file, which can hold passwords, so the quoted text is left out."""
    if not isinstance(error, MarkedYAMLError):
        return str(error)
    texts = [re.sub(r"""["'].*""", '…', text, flags=re.DOTALL) for text in (error.context, error.problem) if text]
    mark = error.problem_mark or error.context_mark
    position = f' (line {mark.line + 1}, column {mark.column + 1})' if mark else ''
    return ', '.join(texts) + position


def parse_arguments():
    parser = argparse.ArgumentParser(description='Convert a values file of the ILM chart to the layout in which Core '
                                                 'has its own chart. The result goes to the standard output.')
    parser.add_argument('file', nargs='?', type=Path, help='values file to convert')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true',
                      help='only list what a conversion would change, and exit 1 when there is anything')
    mode.add_argument('--paths', help='print the new path of each of these comma-separated paths, as used in --set')
    arguments = parser.parse_args()
    if (arguments.file is None) == (arguments.paths is None):
        parser.error('give either a values file or --paths')
    return arguments


def migrate(file, keys, check):
    """Convert or check a file and return the exit code."""
    # Decoded without the translation of line ends, so that an unchanged file comes out byte for byte.
    text = file.read_bytes().decode()
    converter = Converter(text, keys)
    if check:
        print('\n'.join(converter.changes), end='\n' if converter.changes else '')
        return 1 if converter.changes else 0
    for change in converter.changes:
        print(change, file=sys.stderr)
    for warning in chain(template_warnings(converter.file.values), certificate_warnings(converter.file.values)):
        print(f'WARNING: {warning}', file=sys.stderr)
    sys.stdout.write(''.join(converter.file.lines) if converter.changes else text)
    return 0


def main():
    arguments = parse_arguments()
    keys = YAML(typ='safe').load(KEYS_FILE)
    if arguments.paths is not None:
        for path in arguments.paths.split(','):
            print(f'{path} -> {new_path(path, keys)}')
        return 0
    try:
        return migrate(arguments.file, keys, arguments.check)
    except (OSError, UnicodeDecodeError, YAMLError, ConversionError) as error:
        print(f'{arguments.file}: {describe(error)}', file=sys.stderr)
        return 2
    except ValueError:
        # The message of the parser quotes the value, which can be a password.
        print(f'{arguments.file}: a value does not fit its YAML type', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
