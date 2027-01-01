"""Render the two registration jobs: the nodes they run on, the values their commands see and how Helm treats them."""
import json
import re
import subprocess
import tempfile
from pathlib import Path
import unittest

from helm_render import connectors_jobs, object_by_name, render, render_release, render_upgrade
from test_value_checks import values_with

ADMIN = {'core.registerAdmin': {'enabled': True, 'source': 'generated'}}
# The connectors of the synthetic values, one name for each interface version
ENABLED = {
    'Common-Credential-Connector', 'Common-Credential-Connector-v2', 'Network-Discovery-Provider-v2',
    'Keystore-Entity-Provider', 'Software-Cryptography-Provider', 'Software-Cryptography-Provider-v2',
    'PyADCS-Connector', 'OTPKI-Connector', 'HashiCorp-Vault-Connector', 'HashiCorp-Vault-Connector-v2',
    'Email-Notification-Provider', 'CT-Logs-Discovery-Provider', 'Webhook-Notification-Provider',
}
PLACEMENT = {
    'nodeSelector': {'disktype': 'ssd'},
    'tolerations': [{'key': 'dedicated', 'operator': 'Equal', 'value': 'ilm', 'effect': 'NoSchedule'}],
    'affinity': {'nodeAffinity': {'requiredDuringSchedulingIgnoredDuringExecution': {'nodeSelectorTerms': [
        {'matchExpressions': [{'key': 'zone', 'operator': 'In', 'values': ['a']}]}]}}},
}
# Stubs for the commands of the script. The clock advances only with `sleep` and with each request, which takes $TAKES
# seconds, so the limits pass without waiting. `curl` records each request and answers with $ANSWER and $STATUS, which
# can be a shell expression, or with 503 when the request has the text $BROKEN. The first $DOWN requests do not reach Core.
STUBS = {
    'date': 'cat "$STATE/clock" 2>/dev/null || echo 0',
    'sleep': 'echo $(($(date) + $1)) > "$STATE/clock"',
    'curl': '''printf '%s\\n' "$*" >> "$STATE/requests"
sleep "${TAKES:-10}"
[ "$(wc -l < "$STATE/requests")" -gt "${DOWN:-0}" ] || { printf 'refused\\n000'; exit 7; }
case "$*" in *"${BROKEN:-nothing}"*) printf 'unreachable\\n503' ;; *) printf '%s\\n%s' "${ANSWER:-answer}" "$(eval "echo $STATUS")" ;; esac''',
}


def connectors_job(settings=None, renderer=render):
    job, = connectors_jobs(renderer('ilm', values_with(settings or {})))
    return job


def pods(settings):
    objects = render('ilm', values_with({**ADMIN, **settings}))
    admin = object_by_name(objects, 'Job', 'czertainly-develop-register-admin-job')
    connectors, = connectors_jobs(objects)
    return {'admin': admin['spec']['template']['spec'], 'connectors': connectors['spec']['template']['spec']}


def run_script(settings=None, renderer=render, **environment):
    """Run the script of the connectors job with the stubs; return its output and the requests it sent."""
    script = connectors_job(settings, renderer)['spec']['template']['spec']['containers'][0]['command'][2]
    with tempfile.TemporaryDirectory(prefix='ilm-register-connectors-') as tmp:
        for name, body in STUBS.items():
            stub = Path(tmp) / name
            stub.write_text(f'#!/bin/sh\n{body}\n')
            stub.chmod(0o755)
        result = subprocess.run(['/bin/sh', '-c', script], capture_output=True, text=True, timeout=120,
                                env={'PATH': f'{tmp}:/usr/bin:/bin', 'STATE': tmp, 'STATUS': '201', **environment})
        if result.returncode:
            raise AssertionError(f'The script failed: {result.stdout}{result.stderr}')
        return result.stdout, (Path(tmp) / 'requests').read_text().splitlines()


class PlacementTest(unittest.TestCase):
    def test_jobs_run_on_the_chosen_nodes(self):
        for job, spec in pods(PLACEMENT).items():
            with self.subTest(job=job):
                self.assertEqual(PLACEMENT, {key: spec.get(key) for key in PLACEMENT})

    def test_jobs_run_anywhere_by_default(self):
        for job, spec in pods({}).items():
            with self.subTest(job=job):
                self.assertEqual(set(), PLACEMENT.keys() & spec.keys())


class CommandTest(unittest.TestCase):
    def test_command_of_the_connectors_job_sees_the_values_of_core(self):
        job = connectors_job({'core.service.port': 8765, 'core.curl.image.command': ['sh', '{{ .Values.service.port }}'],
                              'core.curl.image.args': ['{{ .Values.service.port }}', '{{ .Release.Name }}']})
        container = job['spec']['template']['spec']['containers'][0]
        self.assertEqual(['sh', '8765'], [str(text) for text in container['command']])
        self.assertEqual(['8765', 'czertainly-develop'], [str(text) for text in container['args']])


class ConnectorsJobTest(unittest.TestCase):
    def test_helm_does_not_wait_for_the_job(self):
        for renderer in (render, render_upgrade):
            with self.subTest(renderer=renderer.__name__):
                annotations = connectors_job(renderer=renderer)['metadata'].get('annotations', {})
                self.assertEqual([], [key for key in annotations if key.startswith('helm.sh/')])

    def test_a_changed_pod_gets_a_new_job(self):
        """Kubernetes refuses a change of the pod template of a Job."""
        first, same, changed = (connectors_job(settings)['metadata']['name'] for settings in (
            {}, {}, {'core.curl.image.tag': 'other'}))
        self.assertRegex(first, r'^czertainly-develop-register-connectors-[0-9a-f]{8}$')
        self.assertEqual(first, same)
        self.assertNotEqual(first, changed)

    def test_network_policies_can_select_the_pod(self):
        labels = connectors_job()['spec']['template']['metadata']['labels']
        self.assertEqual('register-connectors', labels['app.kubernetes.io/component'])
        self.assertEqual('czertainly-develop', labels['app.kubernetes.io/instance'])

    def test_name_stays_valid_when_the_release_name_is_cut(self):
        for release in ('a' * 33 + '.x', 'a' * 33 + '-x', 'a' * 53):
            with self.subTest(release=release):
                job, = connectors_jobs(render_release(release, values_with({})))
                self.assertRegex(job['metadata']['name'], r'^a{33,34}-register-connectors-[0-9a-f]{8}$')
                self.assertLessEqual(len(job['metadata']['name']), 63)


class ScriptTest(unittest.TestCase):
    def test_each_connector_is_registered_once(self):
        for status, text in (('201', 'Registered: '), ('409', 'Name or address already registered: ')):
            for renderer in (render, render_upgrade):
                with self.subTest(status=status, renderer=renderer.__name__):
                    output, requests = run_script(renderer=renderer, STATUS=status)
                    self.assertEqual(len(ENABLED), len(requests))
                    self.assertEqual(ENABLED, {line.removeprefix(text).split(' ')[0] for line in output.splitlines()
                                               if line.startswith(text)})

    def test_log_has_the_answer_of_core_to_a_name_it_already_has(self):
        output, _ = run_script(STATUS='409', ANSWER='identified by X already exists')
        self.assertEqual(len(ENABLED), output.count('identified by X already exists'))

    def test_connectors_that_core_refuses_end_the_script_early(self):
        for seconds, rounds in (('3', 7), ('10', 3)):
            with self.subTest(seconds_of_a_request=seconds):
                output, requests = run_script(STATUS='422', TAKES=seconds)
                self.assertEqual(len(ENABLED), output.count('Not registered: '))
                self.assertEqual(rounds * len(ENABLED), len(requests))

    def test_refused_connectors_do_not_end_the_wait_for_another_one(self):
        # The other answer comes at the end of a round that is longer than the limit of the refusals.
        output, requests = run_script(STATUS='422', BROKEN='"Webhook-Notification-Provider"', TAKES='30')
        self.assertEqual(len(ENABLED), output.count('Not registered: '))
        self.assertEqual(7 * len(ENABLED), len(requests))

    def test_another_answer_when_the_limit_of_the_refusals_passes_keeps_the_job_waiting(self):
        # One connector stays open. Its request at 300 seconds gets another answer, and the next one registers it.
        status = '$(t=$(date); case "$*" in (*Webhook-Notification-Provider*) ' \
                 '[ $t -gt 300 ] || { echo 422; exit; }; [ $t -gt 310 ] || { echo 503; exit; } ;; esac; echo 201)'
        output, _ = run_script(STATUS=status)
        self.assertNotIn('Not registered', output)
        self.assertEqual(len(ENABLED), output.count('Registered: '))

    def test_requests_have_the_form_of_their_interface_version(self):
        _, requests = run_script({'core.service.port': 8765, 'commonCredentialProvider.service.port': 9999})
        url = 'http://common-credential-provider-service:9999'
        for version, body in (
                ('v1', {'name': 'Common-Credential-Connector', 'url': url, 'authType': 'none'}),
                ('v2', {'name': 'Common-Credential-Connector-v2', 'version': 'v2', 'url': url, 'authType': 'none',
                        'customAttributes': []})):
            with self.subTest(version=version):
                request, = [line for line in requests if f'"{body["name"]}"' in line]
                self.assertEqual(body, json.loads(re.search(r'--data (\S+)', request)[1]))
                self.assertIn(f'http://core-service:8765/api/{version}/connector/register', request)

    def test_registration_waits_for_core(self):
        output, _ = run_script(DOWN='30')
        self.assertEqual(len(ENABLED), output.count('Registered: '))
        self.assertNotIn('Not registered', output)

    def test_core_that_never_answers_ends_the_script(self):
        output, _ = run_script(DOWN='1000000')
        self.assertEqual(len(ENABLED), output.count('Not registered: '))

    def test_broken_connector_does_not_hold_back_the_others(self):
        output, requests = run_script(BROKEN='"Common-Credential-Connector"')
        self.assertEqual(1, output.count('Not registered: '))
        self.assertEqual(len(ENABLED) - 1, output.count('Registered: '))
        # Each of the others has its turn before the broken one gets its second.
        self.assertEqual(len(ENABLED), len(set(requests[:len(ENABLED)])))


if __name__ == '__main__':
    unittest.main()
