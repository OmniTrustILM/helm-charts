"""Send the requests of edge-requests.yaml through Traefik and the HTTPRoute that the chart renders without Kong.

One server stands for all services of the platform. It listens on a port for each of them and answers with what it got.
"""
import argparse
from contextlib import contextmanager
import http.client
import json
import re
import subprocess
import sys
import time

import yaml

from helm_render import HELM
from test_edge_requests import BACKENDS, edge_requests, expected_answer
from test_gateway_api import EVERYTHING, routes

GATEWAY_API = 'https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.1/standard-install.yaml'
TRAEFIK_CHART = ('traefik', '--repo', 'https://traefik.github.io/charts', '--version', '43.4.0')
TRAEFIK_VALUES = {
    'gateway': {'name': 'edge'},
    'providers': {'kubernetesGateway': {'enabled': True}, 'kubernetesCRD': {'enabled': False},
                  'kubernetesIngress': {'enabled': False}},
}
HOST = 'ilm.example.com'
CERTIFICATE_HEADER = 'ssl-client-cert'
SERVICES = {address: 9001 + index for index, address in enumerate(BACKENDS.values())}
TIMEOUT = 300  # seconds for each thing that the cluster has to start
ECHO_SERVER = f"""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

class Echo(BaseHTTPRequestHandler):
    def answer(self):
        body = json.dumps({{'port': self.server.server_port, 'path': self.path,
                           'headers': [name.lower() for name in self.headers]}}).encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    do_GET = do_POST = do_PUT = answer

for port in {list(SERVICES.values())}:
    threading.Thread(target=ThreadingHTTPServer(('', port), Echo).serve_forever).start()
"""


def run(*command, **options):
    return subprocess.run(list(command), check=True, text=True, **options)


def apply(namespace, objects):
    run('kubectl', 'apply', '-n', namespace, '-f', '-', input=yaml.safe_dump_all(objects))


def echo_objects():
    labels = {'app': 'echo'}
    first_port = min(SERVICES.values())
    container = {'name': 'echo', 'image': 'python:3.15-alpine', 'command': ['python', '-c', ECHO_SERVER],
                 'readinessProbe': {'tcpSocket': {'port': first_port}}}
    yield {'apiVersion': 'v1', 'kind': 'Pod', 'metadata': {'name': 'echo', 'labels': labels},
           'spec': {'containers': [container], 'terminationGracePeriodSeconds': 0}}
    for address, target in SERVICES.items():
        name, port = address.split(':')
        yield {'apiVersion': 'v1', 'kind': 'Service', 'metadata': {'name': name},
               'spec': {'selector': labels, 'ports': [{'port': int(port), 'targetPort': target}]}}


def install(namespace):
    run('kubectl', 'apply', '--server-side', '-f', GATEWAY_API)
    run(HELM, 'upgrade', '--install', 'traefik', *TRAEFIK_CHART, '-n', namespace, '--create-namespace', '-f', '-',
        input=yaml.safe_dump(TRAEFIK_VALUES))
    route, = routes({**EVERYTHING, 'global.hostName': HOST, 'global.auth.header.certificate': CERTIFICATE_HEADER,
                     'gatewayApi.parentRefs': [{'name': 'edge'}]})
    apply(namespace, [*echo_objects(), route])
    for condition, target in (('Ready', 'pod/echo'), ('Available', 'deployment/traefik'), ('Programmed', 'gateway/edge')):
        run('kubectl', 'wait', '-n', namespace, f'--for=condition={condition}', target, f'--timeout={TIMEOUT}s')


@contextmanager
def forwarded_port(namespace):
    """A free local port that leads to Traefik."""
    command = ['kubectl', 'port-forward', '-n', namespace, 'service/traefik', ':80']
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process:
        try:
            line = process.stdout.readline()
            found = re.search(r'127\.0\.0\.1:(\d+)', line)
            if not found:
                raise RuntimeError(f'kubectl port-forward gave no port: {line!r}')
            yield int(found[1])
        finally:
            process.terminate()


def send(port, request):
    """The answer in the form of expected_answer, and whether the service got the client certificate header."""
    method, _, address = request.partition(' ')
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=30)
    try:
        connection.request(method, address, headers={'Host': HOST, CERTIFICATE_HEADER: 'certificate'})
        response = connection.getresponse()
        body = response.read()
    finally:
        connection.close()
    if response.status != 200:
        return {'status': response.status}, False
    got = json.loads(body)
    service = next(address for address, target in SERVICES.items() if target == got['port'])
    return {'backend': service, 'path': got['path']}, CERTIFICATE_HEADER in got['headers']


def wait_for_route(port, request):
    """Traefik takes a route some time after it accepted it."""
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        try:
            last = send(port, request)[0]
            if 'backend' in last:
                return
        except (OSError, http.client.HTTPException) as error:
            last = error
        time.sleep(1)
    raise RuntimeError(f'Traefik did not serve the route within {TIMEOUT} seconds, last answer to {request}: {last!r}')


def check(port):
    """The number of requests with another answer than the one of the file."""
    entries = edge_requests()
    wait_for_route(port, next(entry['request'] for entry in entries if 'backend' in entry))
    failed = 0
    for entry in entries:
        expected = expected_answer(entry, 'gatewayApi')
        has_header = 'backend' in expected and expected['backend'] != BACKENDS['mcp']
        actual = send(port, entry['request'])
        passed = actual == (expected, has_header)
        failed += not passed
        print('ok    ' if passed else 'FAILED', entry['request'], '->', actual, '' if passed else f'expected {expected, has_header}')
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--namespace', default='ilm-edge', help='namespace to create')
    namespace = parser.parse_args().namespace
    install(namespace)
    with forwarded_port(namespace) as port:
        failed = check(port)
    print(f'FAILED: {failed} requests' if failed else 'PASSED')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
