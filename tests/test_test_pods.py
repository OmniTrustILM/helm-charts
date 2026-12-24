"""Render contract of the test-connection pods: none is selected by a Service of its release."""
import unittest

from helm_render import ROOT, render, synthetic_values

CHARTS = sorted(path.parent.name for path in (ROOT / 'charts').glob('*/Chart.yaml'))


def is_test_pod(obj):
    return obj['kind'] == 'Pod' and obj['metadata'].get('annotations', {}).get('helm.sh/hook') == 'test'


class TestPodTest(unittest.TestCase):
    def test_no_service_selects_the_test_pod(self):
        for chart in CHARTS:
            with self.subTest(chart=chart):
                objects = render(chart, synthetic_values(chart))
                # The umbrella also renders the test pods of its subcharts; those of this repository are checked on their own.
                pods = [obj for obj in objects if is_test_pod(obj)
                        and obj['metadata']['labels']['helm.sh/chart'].startswith(f'{chart}-')]
                selectors = [obj['spec']['selector'] for obj in objects
                             if obj['kind'] == 'Service' and obj['spec'].get('selector')]
                self.assertTrue(pods)
                self.assertTrue(selectors)
                for pod in pods:
                    labels = pod['metadata']['labels'].items()
                    for selector in selectors:
                        self.assertFalse(selector.items() <= labels, f"{pod['metadata']['name']}: {selector}")


if __name__ == '__main__':
    unittest.main()
