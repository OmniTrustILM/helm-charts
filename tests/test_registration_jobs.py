"""Render what the two registration jobs share: the nodes they run on and the values their commands see."""
import unittest

from helm_render import object_by_name, render
from test_value_checks import values_with

JOBS = {
    'czertainly-develop-register-admin-job': {'core.registerAdmin': {'enabled': True, 'source': 'generated'}},
    'czertainly-develop-register-connectors-job': {},
}
PLACEMENT = {
    'nodeSelector': {'disktype': 'ssd'},
    'tolerations': [{'key': 'dedicated', 'operator': 'Equal', 'value': 'ilm', 'effect': 'NoSchedule'}],
    'affinity': {'nodeAffinity': {'requiredDuringSchedulingIgnoredDuringExecution': {'nodeSelectorTerms': [
        {'matchExpressions': [{'key': 'zone', 'operator': 'In', 'values': ['a']}]}]}}},
}


def pod(settings, job):
    objects = render('ilm', values_with(settings))
    return object_by_name(objects, 'Job', job)['spec']['template']['spec']


class PlacementTest(unittest.TestCase):
    def test_jobs_run_on_the_chosen_nodes(self):
        for job, settings in JOBS.items():
            with self.subTest(job=job):
                spec = pod({**settings, **PLACEMENT}, job)
                self.assertEqual(PLACEMENT, {key: spec.get(key) for key in PLACEMENT})

    def test_jobs_run_anywhere_by_default(self):
        for job, settings in JOBS.items():
            with self.subTest(job=job):
                self.assertEqual(set(), PLACEMENT.keys() & pod(settings, job).keys())


class CommandTest(unittest.TestCase):
    def test_command_of_the_connectors_job_sees_the_values_of_core(self):
        spec = pod({'core.service.port': 8765, 'core.curl.image.command': ['sh', '{{ .Values.service.port }}'],
                    'core.curl.image.args': ['{{ .Values.service.port }}', '{{ .Release.Name }}']},
                   'czertainly-develop-register-connectors-job')
        container = spec['containers'][0]
        self.assertEqual(['sh', '8765'], [str(text) for text in container['command']])
        self.assertEqual(['8765', 'czertainly-develop'], [str(text) for text in container['args']])


if __name__ == '__main__':
    unittest.main()
