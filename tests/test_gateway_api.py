"""The HTTPRoute of the chart: when it renders, its rules with and without Kong, and where they send a request."""
import unittest

from helm_render import render
from test_edge_requests import edge_requests, expected_answer
from test_ui_gateway_switches import GATEWAY, UI
from test_value_checks import ValueChecksTest, values_with

PARENTS = [{'name': 'shared', 'namespace': 'gateways'}]
ON = {'gatewayApi.enabled': True, 'gatewayApi.parentRefs': PARENTS}
DIRECT = {**ON, GATEWAY: False}
MCP = {'global.mcp': {'enabled': True, 'clientSecret': 'mcp-secret'}}
EVERYTHING = {**DIRECT, **MCP, 'global.messaging.remoteAccess': True}


def routes(settings):
    return [obj for obj in render('ilm', values_with(settings)) if obj['kind'] == 'HTTPRoute']


def backend(rule):
    """The name and the port of the only backend of a rule."""
    target, = rule['backendRefs']
    return f'{target["name"]}:{target["port"]}'


def matches_path(match, path):
    """Gateway API compares whole path segments and ignores a slash at the end of a prefix."""
    value = match['path']['value']
    if match['path']['type'] == 'Exact':
        return path == value
    return path == value.rstrip('/') or path.startswith(value.rstrip('/') + '/')


def rewritten(rule, match, path):
    for rule_filter in rule.get('filters', []):
        if rule_filter['type'] == 'URLRewrite':
            change = rule_filter['urlRewrite']['path']
            if change['type'] == 'ReplaceFullPath':
                return change['replaceFullPath']
            rest = path[len(match['path']['value'].rstrip('/')):]
            return (change['replacePrefixMatch'].rstrip('/') + rest) or '/'
    return path


def answer(rules, request):
    """Where a Gateway sends a request: an exact path comes first, then the longest prefix."""
    method, _, address = request.partition(' ')
    path, mark, query = address.partition('?')
    found = [(rule, match) for rule in rules for match in rule['matches']
             if match.get('method', method) == method and matches_path(match, path)]
    if not found:
        return {'status': 404}
    rule, match = max(found, key=lambda pair: (pair[1]['path']['type'] == 'Exact', len(pair[1]['path']['value'])))
    return {'backend': backend(rule), 'path': rewritten(rule, match, path) + mark + query}


class HTTPRouteTest(unittest.TestCase):
    def route(self, settings):
        found = routes(settings)
        self.assertEqual(1, len(found))
        return found[0]['spec']

    def backends(self, settings):
        return {backend(rule).split(':')[0] for rule in self.route(settings)['rules']}

    def test_off_by_default(self):
        self.assertEqual([], routes({}))
        self.assertEqual([], routes({GATEWAY: False, 'gatewayApi.parentRefs': PARENTS}))

    def test_parents_are_the_ones_of_the_values(self):
        self.assertEqual(PARENTS, self.route(ON)['parentRefs'])

    def test_host_name_is_the_one_of_the_platform(self):
        self.assertEqual(['ilm.example.invalid'], self.route(ON)['hostnames'])
        names = ['a.example.com', 'b.example.com']
        self.assertEqual(names, self.route({**ON, 'gatewayApi.hostnames': names})['hostnames'])

    def test_name_is_the_one_of_core(self):
        route, = routes({**ON, 'core.fullnameOverride': 'own-name'})
        self.assertEqual('own-name', route['metadata']['name'])

    def test_kong_gets_everything(self):
        for settings in (ON, {**EVERYTHING, GATEWAY: True}):
            with self.subTest(settings=settings):
                self.assertEqual([{'matches': [{'path': {'type': 'PathPrefix', 'value': '/'}}],
                                   'backendRefs': [{'name': 'api-gateway-service', 'port': 8000}]}],
                                 self.route(settings)['rules'])
        port = self.route({**ON, 'apiGateway.service.consumer.port': 8123})['rules'][0]['backendRefs'][0]['port']
        self.assertEqual(8123, port)

    def test_part_that_is_off_has_no_rule(self):
        everything = {'core-service', 'fe-administrator-service', 'keycloak-internal-service', 'messaging-service',
                      'mcp-server-service'}
        self.assertEqual(everything, self.backends(EVERYTHING))
        for name, settings in (
                ('fe-administrator-service', {UI: False}),
                ('keycloak-internal-service', {'global.keycloak.enabled': False, 'global.mcp': {'enabled': False}}),
                ('messaging-service', {'global.messaging.remoteAccess': False}),
                ('messaging-service', {'messagingService.enabled': False, 'global.messaging.external': {
                    'enabled': True, 'host': 'broker.example.com', 'amqp': {'port': 5671}}}),
                ('mcp-server-service', {'global.mcp': {'enabled': False}})):
            with self.subTest(settings=settings):
                self.assertNotIn(name, self.backends({**EVERYTHING, **settings}))

    def test_mcp_server_is_found_under_its_own_name(self):
        for name, service in (('on', 'on'), ('', 'czertainly-develop-mcp-server')):
            with self.subTest(name=name):
                self.assertIn(service, self.backends({**EVERYTHING, 'mcpServer.service': {'name': name}}))

    def test_null_gives_the_defaults(self):
        self.assertEqual([], routes({'gatewayApi': None}))
        self.assertEqual(self.route(ON), self.route({**ON, 'gatewayApi.timeouts': None}))

    def test_ports_are_the_ones_of_the_services(self):
        ports = {'core-service': 9001, 'fe-administrator-service': 9002, 'messaging-service': 9004}
        rules = self.route({**EVERYTHING, 'core.service.port': 9001, 'feAdministrator.service.port': 9002,
                            'messagingService.service.client.http.port': 9004})['rules']
        for rule in rules:
            name, port = backend(rule).split(':')
            self.assertEqual(ports.get(name, 8080), int(port))

    def test_est_has_a_rule_for_each_method(self):
        """A rule that replaces a prefix can have only one match."""
        rules = [rule for rule in self.route(DIRECT)['rules']
                 if any(match['path']['value'] == '/.well-known/est' for match in rule['matches'])]
        self.assertEqual([['GET'], ['POST']], [[match['method'] for match in rule['matches']] for rule in rules])

    def test_only_mcp_loses_the_certificate_header(self):
        for settings, header in (({}, 'ssl-client-cert'), ({'global.auth.header.certificate': 'X-Cert'}, 'X-Cert')):
            with self.subTest(header=header):
                for rule in self.route({**EVERYTHING, **settings})['rules']:
                    removed = [name for rule_filter in rule.get('filters', [])
                               if rule_filter['type'] == 'RequestHeaderModifier'
                               for name in rule_filter['requestHeaderModifier']['remove']]
                    self.assertEqual([header] if backend(rule).startswith('mcp-') else [], removed)

    def test_timeout_is_set_on_every_rule_or_on_none(self):
        for settings in (ON, EVERYTHING):
            with self.subTest(settings=settings):
                self.assertTrue(all('timeouts' not in rule for rule in self.route(settings)['rules']))
                rules = self.route({**settings, 'gatewayApi.timeouts.request': '90s'})['rules']
                self.assertTrue(all(rule['timeouts'] == {'request': '90s'} for rule in rules))

    def test_requests_reach_their_backends(self):
        rules = self.route(EVERYTHING)['rules']
        for entry in edge_requests():
            with self.subTest(request=entry['request']):
                self.assertEqual(expected_answer(entry, 'gatewayApi'), answer(rules, entry['request']))


class GatewayApiCheckTest(ValueChecksTest):
    def test_parents_are_required(self):
        for settings in ({}, {GATEWAY: False}, {'gatewayApi.parentRefs': None}):
            with self.subTest(settings=settings):
                self.assert_refused({'gatewayApi.enabled': True, **settings},
                                    'gatewayApi.enabled (true) requires gatewayApi.parentRefs')

    def test_host_name_is_required(self):
        self.assert_refused({**ON, 'global.hostName': '', 'global.keycloak.enabled': False},
                            'gatewayApi.enabled (true) requires a host name: set global.hostName or gatewayApi.hostnames')

    def test_switch_must_not_be_a_text(self):
        self.assert_refused({**ON, 'gatewayApi.enabled': 'false'}, 'gatewayApi.enabled must be true or false')


if __name__ == '__main__':
    unittest.main()
