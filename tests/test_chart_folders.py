"""Only the umbrella chart is released from this repository."""
import unittest

from helm_render import ROOT


class ChartFolders(unittest.TestCase):
    def test_only_the_umbrella_chart_is_here(self):
        charts = sorted(path.parent.name for path in ROOT.glob('charts/*/Chart.yaml'))
        self.assertEqual(charts, ['ilm'], 'Every other chart is released from the repository of its component. '
                         'A copy here would publish a competing version and move its 0.0.0 tag.')


if __name__ == '__main__':
    unittest.main()
