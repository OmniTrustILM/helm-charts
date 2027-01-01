"""Render charts from a checkout instead of the registry."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

import yaml

import helm_render
from helm_render import render, synthetic_values

UMBRELLA = helm_render.ROOT / 'charts' / 'ilm' / 'Chart.yaml'


class ChartOverridesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='ilm-chart-override-')
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def set_environment(self, **variables):
        """Set only the given override variables, whatever the suite runs with."""
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        for name in ('ILM_CHART_OVERRIDES', 'MCP_SERVER_CHART'):
            os.environ.pop(name, None)
        os.environ.update(variables)


class ChartOverridesParsingTest(ChartOverridesTest):
    def checkout(self, name):
        path = self.tmp / name
        path.mkdir()
        (path / 'Chart.yaml').write_text('name: synthetic\n')
        return str(path)

    def overrides(self, **variables):
        self.set_environment(**variables)
        return helm_render._chart_overrides()

    def test_no_variable_means_no_override(self):
        self.assertEqual({}, self.overrides())
        self.assertEqual({}, self.overrides(ILM_CHART_OVERRIDES='', MCP_SERVER_CHART=''))

    def test_entries_name_the_chart_and_its_checkout(self):
        one, two = self.checkout('one'), self.checkout('two')
        self.assertEqual({'auth-service': one}, self.overrides(ILM_CHART_OVERRIDES=f'auth-service={one}'))
        self.assertEqual({'auth-service': one, 'pg-bouncer': two},
                         self.overrides(ILM_CHART_OVERRIDES=f'auth-service={one},pg-bouncer={two}'))

    def test_mcp_server_chart_is_a_short_form(self):
        one, two = self.checkout('one'), self.checkout('two')
        self.assertEqual({'mcp-server': one}, self.overrides(MCP_SERVER_CHART=one))
        self.assertEqual({'mcp-server': one, 'auth-service': two},
                         self.overrides(MCP_SERVER_CHART=one, ILM_CHART_OVERRIDES=f'auth-service={two}'))

    def test_explicit_entry_wins_over_the_short_form(self):
        one, two = self.checkout('one'), self.checkout('two')
        self.assertEqual({'mcp-server': two},
                         self.overrides(MCP_SERVER_CHART=one, ILM_CHART_OVERRIDES=f'mcp-server={two}'))

    def test_malformed_entries_are_rejected(self):
        valid = self.checkout('valid')
        for entries in ('auth-service', f'={valid}', 'auth-service=', f'auth-service={valid},',
                        f'auth-service={self.tmp}'):
            with self.subTest(entries=entries), self.assertRaises(AssertionError):
                self.overrides(ILM_CHART_OVERRIDES=entries)
        with self.assertRaises(AssertionError):
            self.overrides(MCP_SERVER_CHART=str(self.tmp))

    def test_checkout_with_a_symbolic_link_is_rejected(self):
        checkout = self.checkout('linked')
        (Path(checkout) / 'outside').symlink_to(self.tmp)
        with self.assertRaisesRegex(AssertionError, 'symbolic link'):
            self.overrides(ILM_CHART_OVERRIDES=f'auth-service={checkout}')

    def test_checkout_that_is_a_symbolic_link_is_rejected(self):
        link = self.tmp / 'link'
        link.symlink_to(self.checkout('target'))
        with self.assertRaisesRegex(AssertionError, 'symbolic link'):
            self.overrides(ILM_CHART_OVERRIDES=f'auth-service={link}')

    def test_name_has_to_be_the_name_of_a_dependency(self):
        checkout = self.checkout('checkout')
        for name in ('no-such-chart', 'authService'):
            with self.subTest(name=name), self.assertRaisesRegex(AssertionError, f'{name}.*not its alias'):
                self.overrides(ILM_CHART_OVERRIDES=f'{name}={checkout}')


class ChartOverridesRenderTest(ChartOverridesTest):
    def setUp(self):
        super().setUp()
        umbrella = UMBRELLA.read_bytes()
        self.addCleanup(lambda: self.assertEqual(umbrella, UMBRELLA.read_bytes()))
        pin = next(d for d in yaml.safe_load(umbrella)['dependencies'] if d['name'] == 'auth-service')
        self.pinned_version = pin['version']
        self.checkout = self.tmp / 'auth-service'
        shutil.copytree(helm_render._pull_oci(f"{pin['repository']}/auth-service", pin['version']), self.checkout)
        # Keeps the overrides of the other charts.
        others = [f'{name}={path}' for name, path in helm_render._chart_overrides().items() if name != 'auth-service']
        self.set_environment(ILM_CHART_OVERRIDES=','.join([f'auth-service={self.checkout}', *others]))
        self.clear_builds()
        self.addCleanup(self.clear_builds)

    def clear_builds(self):
        helm_render._build.cache_clear()
        helm_render._tree.cache_clear()

    def change_metadata(self, **fields):
        path = self.checkout / 'Chart.yaml'
        path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), **fields}))

    def labels(self, chart, label):
        return {obj['metadata'].get('labels', {}).get(label) for obj in render(chart, synthetic_values(chart))}

    def test_other_version_replaces_the_pinned_one(self):
        self.change_metadata(version='0.0.0-override')
        charts = self.labels('ilm', 'helm.sh/chart')
        # Helm names a dependency by its alias.
        self.assertIn('authService-0.0.0-override', charts)
        self.assertNotIn(f'authService-{self.pinned_version}', charts)

    def test_pinned_version_keeps_the_umbrella_metadata(self):
        self.change_metadata(appVersion='override-marker')
        self.assertIn('override-marker', self.labels('ilm', 'app.kubernetes.io/version'))
        expected, built = (yaml.safe_load(path.read_text())
                           for path in (UMBRELLA, helm_render.chart_path('ilm') / 'Chart.yaml'))
        for dependency in expected['dependencies'] + built['dependencies']:
            if dependency['name'] != 'auth-service':
                # Another override of the suite may have another version.
                del dependency['version']
        self.assertEqual(expected, built)

    def test_baseline_keeps_the_published_chart(self):
        self.change_metadata(version='0.0.0-override')
        with mock.patch.object(helm_render, 'BASELINE', 'HEAD'):
            chart = helm_render._build('ilm', True) / 'charts' / 'auth-service' / 'Chart.yaml'
            self.assertEqual(self.pinned_version, yaml.safe_load(chart.read_text())['version'])

    def test_chart_rendered_on_its_own(self):
        self.change_metadata(version='0.0.0-override')
        self.assertIn('auth-service-0.0.0-override', self.labels('auth-service', 'helm.sh/chart'))

    def test_missing_dependencies_are_built_outside_the_checkout(self):
        shutil.rmtree(self.checkout / 'charts')
        self.change_metadata(appVersion='override-marker')
        self.assertIn('override-marker', self.labels('ilm', 'app.kubernetes.io/version'))
        self.assertFalse((self.checkout / 'charts').exists())


if __name__ == '__main__':
    unittest.main()
