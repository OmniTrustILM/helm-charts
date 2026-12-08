"""Render the network discovery provider's Deployment and check its replica count and shutdown grace period."""
import unittest

from helm_render import object_by_name, render, synthetic_values

CHART = 'network-discovery-provider'
DEPLOYMENT = 'network-discovery-provider-deployment'


def deployment(values):
    return object_by_name(render(CHART, values), 'Deployment', DEPLOYMENT)


class NetworkDiscoveryProviderTest(unittest.TestCase):
    def test_global_replica_count_takes_precedence(self):
        values = synthetic_values(CHART)
        values['global']['replicaCount'] = 3
        values['replicaCount'] = 1
        self.assertEqual(deployment(values)['spec']['replicas'], 3)

    def test_termination_grace_period_reaches_the_pod(self):
        for seconds in (45, 0):
            with self.subTest(seconds=seconds):
                values = synthetic_values(CHART)
                values['terminationGracePeriodSeconds'] = seconds
                pod = deployment(values)['spec']['template']['spec']
                self.assertEqual(pod['terminationGracePeriodSeconds'], seconds)


if __name__ == '__main__':
    unittest.main()
