"""Load the converter of the ILM chart, whose file name is no Python module name."""
import importlib.util

from helm_render import ROOT

SCRIPT = ROOT / 'charts' / 'ilm' / 'migrate-values.py'


def _load():
    spec = importlib.util.spec_from_file_location('migrate_values', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


migrate_values = _load()
KEYS = migrate_values.YAML(typ='safe').load(migrate_values.KEYS_FILE)


def convert(text):
    """The text of a values file in the new layout."""
    return ''.join(migrate_values.Converter(text, KEYS).file.lines)
