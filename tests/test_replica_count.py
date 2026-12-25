"""Render the ILM chart scaled to zero."""
import unittest

from helm_render import object_by_name, render, synthetic_values

REGISTER_CONNECTORS = 'czertainly-develop-register-connectors-job'


class ReplicaCountTest(unittest.TestCase):
    def jobs(self, objects):
        return [obj['metadata']['name'] for obj in objects if obj['kind'] == 'Job']

    def render_ilm(self, replicas, autoscaling=False):
        values = synthetic_values('ilm')
        values['global']['replicaCount'] = replicas
        values['autoscaling'] = {'enabled': autoscaling}
        return render('ilm', values)

    def test_global_zero_scales_down_without_registering_connectors(self):
        objects = self.render_ilm(0)
        for name in ('core-deployment', 'auth-deployment', 'scheduler-service-deployment'):
            self.assertEqual(0, object_by_name(objects, 'Deployment', name)['spec']['replicas'])
        self.assertNotIn(REGISTER_CONNECTORS, self.jobs(objects))

    def test_connectors_are_registered_while_core_runs(self):
        self.assertIn(REGISTER_CONNECTORS, self.jobs(self.render_ilm(1)))
        self.assertIn(REGISTER_CONNECTORS, self.jobs(self.render_ilm(0, autoscaling=True)))


if __name__ == '__main__':
    unittest.main()
