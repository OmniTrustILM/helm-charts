"""Render the ILM chart scaled to zero."""
import unittest

from helm_render import object_by_name, render, synthetic_values

REGISTER_CONNECTORS = 'czertainly-develop-register-connectors-job'


class ReplicaCountTest(unittest.TestCase):
    def jobs(self, objects):
        return [obj['metadata']['name'] for obj in objects if obj['kind'] == 'Job']

    def render_ilm(self, replicas, autoscaling=False, local=1):
        values = synthetic_values('ilm')
        values['global']['replicaCount'] = replicas
        values['autoscaling'] = {'enabled': autoscaling}
        values['replicaCount'] = local
        values['authService'] = {'replicaCount': local}
        return render('ilm', values)

    def replicas(self, objects, name):
        return object_by_name(objects, 'Deployment', name)['spec']['replicas']

    def test_global_zero_scales_down_without_registering_connectors(self):
        objects = self.render_ilm(0)
        for name in ('core-deployment', 'auth-deployment', 'scheduler-service-deployment'):
            self.assertEqual(0, self.replicas(objects, name))
        self.assertNotIn(REGISTER_CONNECTORS, self.jobs(objects))

    def test_empty_global_count_uses_the_count_of_each_chart(self):
        for local, expected in ((0, 0), (2, 2), ('', 1)):
            with self.subTest(local=local):
                objects = self.render_ilm('', local=local)
                for name in ('core-deployment', 'auth-deployment'):
                    self.assertEqual(expected, self.replicas(objects, name))
                self.assertEqual(expected > 0, REGISTER_CONNECTORS in self.jobs(objects))

    def test_other_spelling_of_zero_does_not_register_connectors(self):
        self.assertNotIn(REGISTER_CONNECTORS, self.jobs(self.render_ilm('00')))

    def test_connectors_are_registered_while_core_runs(self):
        self.assertIn(REGISTER_CONNECTORS, self.jobs(self.render_ilm(1)))
        self.assertIn(REGISTER_CONNECTORS, self.jobs(self.render_ilm(0, autoscaling=True)))


if __name__ == '__main__':
    unittest.main()
