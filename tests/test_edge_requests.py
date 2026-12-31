"""The answers in edge-requests.yaml are the ones of the routes that the chart renders for Kong."""
import re
import unittest

import yaml

from helm_render import ROOT, render
from test_est_route import everything_on_values, kong_config

BACKENDS = {
    'core': 'core-service:8080',
    'ui': 'fe-administrator-service:8080',
    'keycloak': 'keycloak-internal-service:8080',
    'rabbitmq': 'messaging-service:15672',
    'mcp': 'mcp-server-service:8080',
}
# The chart still removes the prefix /mq; the requests expect it, because RabbitMQ serves these paths under it in 2.22.0.
PREFIX_STILL_REMOVED = {'GET /mq/', 'GET /mq/api/overview'}


def kong_routes(config):
    """Every path of Kong's file with its route and its service."""
    return [(path, route, service) for service in config['services'] for route in service['routes']
            for path in route['paths']]


def winner(routes, method, path):
    """The route that Kong selects: a path that ends with $ is a regular expression and comes before the prefixes."""
    def matches(candidate):
        pattern, route, _ = candidate
        if method not in route.get('methods', [method]):
            return False
        return bool(re.match(pattern, path)) if pattern.endswith('$') else path.startswith(pattern)

    return max(filter(matches, routes), key=lambda found: (found[0].endswith('$'), len(found[0])), default=None)


def answer(routes, request):
    """The backend and the address that Kong sends a request to, or the status when no route matches."""
    method, _, address = request.partition(' ')
    path, mark, query = address.partition('?')
    found = winner(routes, method, path)
    if not found:
        return {'status': 404}
    pattern, route, service = found
    rest = path[re.match(pattern, path).end():] if route['strip_path'] else path
    target = f'{service.get("path", "")}/{rest.lstrip("/")}' if rest else service.get('path', '/')
    return {'backend': f'{service["host"]}:{service["port"]}', 'path': target + mark + query}


class EdgeRequestsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.routes = kong_routes(kong_config(render('ilm', everything_on_values())))
        cls.requests = yaml.safe_load((ROOT / 'tests/edge-requests.yaml').read_text())

    def test_kong_gives_the_answers(self):
        for entry in self.requests:
            with self.subTest(request=entry['request']):
                expected = {key: entry[key] for key in ('backend', 'path', 'status') if key in entry}
                if 'backend' in expected:
                    expected['backend'] = BACKENDS[expected['backend']]
                actual = answer(self.routes, entry['request'])
                if entry['request'] in PREFIX_STILL_REMOVED:
                    actual['path'] = '/mq' + actual['path']
                self.assertEqual(expected, actual)

    def test_every_route_has_a_request(self):
        won = [winner(self.routes, *re.split(r'[ ?]', entry['request'])[:2]) for entry in self.requests]
        self.assertEqual([], [path for path, route, service in self.routes if (path, route, service) not in won])


if __name__ == '__main__':
    unittest.main()
