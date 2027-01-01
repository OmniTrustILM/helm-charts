"""Render the install notes, which `helm template` does not print."""
from pathlib import Path
import shutil
import tempfile
import unittest

from helm_render import _render_path, chart_path, object_by_name
from test_gateway_api import DIRECT, ON
from test_ui_gateway_switches import GATEWAY, ROUTES_PAGE, UI
from test_value_checks import values_with

TEMPLATE = """apiVersion: v1
kind: ConfigMap
metadata:
  name: notes
data:
  text: {{ tpl (.Files.Get "NOTES.txt") . | toJson }}
"""


class NotesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix='ilm-notes-')
        cls.addClassCleanup(tmp.cleanup)
        cls.chart = Path(tmp.name) / 'ilm'
        shutil.copytree(chart_path('ilm'), cls.chart)
        shutil.copy(cls.chart / 'templates' / 'NOTES.txt', cls.chart)
        (cls.chart / 'templates' / 'notes.yaml').write_text(TEMPLATE)

    def notes(self, settings):
        return object_by_name(_render_path(self.chart, values_with(settings)), 'ConfigMap', 'notes')['data']['text']

    def test_node_port_is_the_one_of_the_gateway_for_clients(self):
        text = self.notes({'apiGateway.service.type': 'NodePort'})
        self.assertIn("""-o jsonpath='{.spec.ports[?(@.name=="consumer")].nodePort}' services api-gateway-service)""", text)
        self.assertIn('echo http://$NODE_IP:$NODE_PORT/administrator/\n', text)

    def test_load_balancer_is_the_gateway(self):
        text = self.notes({'apiGateway.service.type': 'LoadBalancer', 'apiGateway.service.consumer.port': 8123})
        self.assertIn('svc -w api-gateway-service', text)
        self.assertIn('get svc --namespace czertainly-develop api-gateway-service --template '
                      '"{{ with index .status.loadBalancer.ingress 0 }}{{ or .ip .hostname }}{{ end }}")', text)
        self.assertIn('echo http://$SERVICE_IP:8123/administrator/\n', text)

    def test_type_of_the_service_of_core_does_not_count(self):
        self.assertIn('port-forward', self.notes({'core.service.type': 'NodePort'}))

    def test_path_of_the_ui_is_the_one_of_the_gateway(self):
        path = {'apiGateway.backend.fe.service.baseUrl': '/ui'}
        self.assertIn('http://127.0.0.1:8080/ui/ ', self.notes(path))
        self.assertIn('  https://ilm.example.invalid/ui/\n', self.notes({**path, 'ingress.enabled': True, 'ingress.class': 'traefik'}))

    def test_demo_gives_a_warning(self):
        warning = 'WARNING: The demo is on (core.demo.enabled: true)'
        self.assertIn(warning, self.notes({}))
        self.assertNotIn(warning, self.notes({'core.demo.enabled': False, 'global.trusted.certificates': 'own CA'}))

    def test_ui_off_gives_no_address_of_the_ui(self):
        for settings in ({}, {'apiGateway.service.type': 'NodePort'}, {'apiGateway.service.type': 'LoadBalancer'},
                         {'ingress.enabled': True, 'ingress.class': 'traefik'}):
            with self.subTest(settings=settings):
                text = self.notes({**settings, UI: False})
                self.assertNotIn('/administrator', text)
                self.assertRegex(text, r'The administrator UI is off.*\n\n1\. Get')

    def test_gateway_off_names_the_page_of_the_routes(self):
        for settings in ({}, {UI: False}):
            with self.subTest(settings=settings):
                text = self.notes({**settings, GATEWAY: False})
                self.assertIn(ROUTES_PAGE, text)
                self.assertNotIn('api-gateway', text)
        self.assertNotIn(ROUTES_PAGE, self.notes({}))

    def test_gateway_off_names_the_route_of_the_chart(self):
        created, missing = 'The HTTPRoute czertainly-develop-platform-core sends', 'the chart creates no other route'
        text = self.notes({GATEWAY: False})
        self.assertIn(missing, text)
        self.assertIn('Set gatewayApi.enabled to true', text)
        text = self.notes(DIRECT)
        self.assertIn(created, text)
        self.assertNotIn(missing, text)

    def test_route_of_the_chart_needs_a_gateway_that_sets_the_certificate_header(self):
        warning = 'Your Gateway must remove the header {} that a caller sends'
        for settings in (ON, DIRECT):
            with self.subTest(settings=settings):
                text = self.notes(settings)
                self.assertIn(warning.format('ssl-client-cert'), text)
                self.assertIn(ROUTES_PAGE, text)
        self.assertIn(warning.format('X-Cert'), self.notes({**ON, 'global.auth.header.certificate': 'X-Cert'}))
        for settings in ({}, {GATEWAY: False}):
            self.assertNotIn('Your Gateway must', self.notes(settings))

    def test_gateway_off_names_the_network_policy_that_admits_only_the_gateway(self):
        key = 'mcpServer.networkPolicy.ingress'
        mcp = {'global.mcp': {'enabled': True, 'clientSecret': 'mcp-secret'}, 'mcpServer.networkPolicy.enabled': True}
        self.assertIn(key, self.notes({**mcp, GATEWAY: False}))
        for settings in (mcp, {**mcp, GATEWAY: False, 'mcpServer.networkPolicy.enabled': False},
                         {**mcp, GATEWAY: False, key: [{'namespaceSelector': {}}]},
                         {**mcp, GATEWAY: False, 'global.mcp': {'enabled': False}}):
            with self.subTest(settings=settings):
                self.assertNotIn(key, self.notes(settings))


if __name__ == '__main__':
    unittest.main()
