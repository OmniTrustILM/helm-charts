"""The routes page names every route of Kong, and the edge requests agree with it."""
import re
import unittest

import yaml

from helm_render import ROOT, render
from test_docs import anchor, section
from test_est_route import everything_on_values, kong_config

DOCS = ROOT / 'charts/ilm/docs'
REQUESTS = ROOT / 'tests/edge-requests.yaml'
BACKENDS = {
    'core': 'core-service:8080',
    'ui': 'fe-administrator-service:8080',
    'keycloak': 'keycloak-internal-service:8080',
    'rabbitmq': 'messaging-service:15672',
    'mcp': 'mcp-server-service:8080',
}
METHODS = {'/.well-known/est': {'GET', 'POST'}}


def page_routes(text):
    """The rows of the route table."""
    lines = [line for line in section(text, 'route-table').splitlines() if line.startswith('|')]
    routes = []
    for line in lines[2:]:
        path, backend, target, need, _ = (cell.strip() for cell in line.strip('|').split(' | '))
        public = re.search(r'`(.+)`', path)[1]
        routes.append({'path': public, 'exact': path.startswith('exactly '), 'backend': backend.strip('`'),
                       'target': public if target == 'unchanged' else target.strip('`'), 'need': need})
    return routes


def kong_routes(config):
    """The path, whether only the path itself matches, and the backend of every route in Kong's file."""
    return {(path.replace('\\', '').rstrip('$/'), path.endswith('$'), f'{service["host"]}:{service["port"]}')
            for service in config['services'] for route in service['routes'] for path in route['paths']}


def winner(routes, path, whole_segments):
    """The route with the longest matching path. A prefix matches whole path segments or plain text."""
    def matches(route):
        if route['exact'] or path == route['path']:
            return path == route['path']
        return path.startswith(route['path'].rstrip('/') + '/' if whole_segments else route['path'])

    return max(filter(matches, routes), key=lambda route: (len(route['path']), route['exact']), default=None)


def answer(routes, request, whole_segments):
    """The answer of an edge that follows the route table."""
    method, _, address = request.partition(' ')
    path, mark, query = address.partition('?')
    route = winner(routes, path, whole_segments)
    if not route or method not in METHODS.get(route['path'], {method}):
        return {'status': 404}
    target = (route['target'] + path[len(route['path']):]).replace('//', '/')
    return {'backend': route['backend'], 'path': target + mark + query}


class RoutesPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = (DOCS / 'routes.md').read_text()
        cls.routes = page_routes(cls.text)
        cls.requests = yaml.safe_load(REQUESTS.read_text())

    def test_page_and_kong_have_the_same_routes(self):
        prefixes = {route['path'] for route in self.routes if not route['exact']}
        # Kong covers the bare path of a prefix with the prefix itself, the page has a row of its own for it.
        page = {(route['path'].rstrip('/'), route['exact'], route['backend']) for route in self.routes
                if not (route['exact'] and route['path'] + '/' in prefixes)}
        self.assertEqual(kong_routes(kong_config(render('ilm', everything_on_values()))), page)

    def test_every_route_says_whether_it_is_needed(self):
        for route in self.routes:
            with self.subTest(path=route['path']):
                self.assertRegex(route['need'], r'^(Mandatory|Optional|Conditional: .+)$')

    def test_every_request_gets_the_answer_of_the_page(self):
        for entry in self.requests:
            plain = {key: value for key, value in entry.items() if key not in ('request', 'gatewayApi')}
            for whole_segments, expected in [(False, plain), (True, entry.get('gatewayApi', plain))]:
                with self.subTest(request=entry['request'], whole_segments=whole_segments):
                    if 'backend' in expected:
                        expected = expected | {'backend': BACKENDS[expected['backend']]}
                    self.assertEqual(expected, answer(self.routes, entry['request'], whole_segments))

    def test_every_route_has_a_request(self):
        won = [winner(self.routes, re.split(r'[ ?]', entry['request'])[1], True)
               for entry in self.requests if 'backend' in entry]
        self.assertEqual([], [route['path'] for route in self.routes if route not in won])

    def test_overview_links_the_page(self):
        self.assertIn('](./routes.md)', (DOCS / 'overview.md').read_text())

    def test_links_of_the_page_resolve(self):
        for file, fragment in re.findall(r'\]\((?:\./([\w-]+\.md))?#([\w-]+)\)', self.text):
            with self.subTest(file=file, fragment=fragment):
                text = (DOCS / file).read_text() if file else self.text
                self.assertIn(fragment, [anchor(heading) for heading in re.findall(r'^#+ (.+)$', text, re.MULTILINE)])


if __name__ == '__main__':
    unittest.main()
