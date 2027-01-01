"""The switches of the administrator UI and of Kong: what each one removes, and what stays."""
import json
import re
import unittest

from helm_render import object_by_name, render
from test_core_chart_move import by_name
from test_est_route import kong_config
from test_value_checks import ValueChecksTest, values_with

UI = 'global.feAdministrator.enabled'
GATEWAY = 'global.apiGateway.enabled'
SIGN_OUT = 'global.feAdministrator.postLogoutUrl'
ROUTES_PAGE = 'https://docs.otilm.com/docs/certificate-key/installation-guide/deployment/routes'


def objects(settings):
    return by_name(render('ilm', values_with(settings)))


class SwitchesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.default = objects({})

    def removed(self, settings):
        """The objects that are gone. The others may differ only in the gateway's configuration and its checksum."""
        found = objects(settings)
        self.assertEqual(set(), found.keys() - self.default.keys())
        kong = {('ConfigMap', 'global-configmap'), ('Deployment', 'api-gateway-deployment')}
        changed = {key for key, obj in found.items() if obj != self.default[key]}
        self.assertLessEqual(changed, kong)
        return self.default.keys() - found.keys()

    def test_switches_are_on_by_default(self):
        self.assertEqual(self.default, objects({UI: True, GATEWAY: True}))

    def test_ui_off_removes_its_objects_and_its_route(self):
        gone = self.removed({UI: False})
        self.assertEqual(5, len(gone), gone)
        self.assertTrue(all('fe-administrator' in name for _, name in gone), gone)
        for settings, expected in (({}, True), ({UI: False}, False)):
            paths = [path for service in kong_config(objects(settings).values())['services']
                     for route in service['routes'] for path in route['paths']]
            self.assertEqual(expected, '/administrator' in paths)

    def test_gateway_off_removes_its_objects_and_its_configuration(self):
        gone = self.removed({GATEWAY: False})
        self.assertIn(('ConfigMap', 'global-configmap'), gone)
        self.assertIn(('Deployment', 'api-gateway-deployment'), gone)
        self.assertTrue(all('api-gateway' in name for _, name in gone - {('ConfigMap', 'global-configmap')}), gone)

    def test_both_off_removes_both(self):
        self.assertEqual(self.removed({UI: False}) | self.removed({GATEWAY: False}),
                         self.removed({UI: False, GATEWAY: False}))

    def test_gateway_off_keeps_the_mcp_server(self):
        mcp = {'global.mcp': {'enabled': True, 'clientSecret': 'mcp-secret'}}
        self.assertIn(('Deployment', 'czertainly-develop-mcp-server'), objects({**mcp, GATEWAY: False}))

    def test_plain_keys_change_nothing(self):
        self.assertEqual(self.default, objects({'apiGateway.enabled': False, 'feAdministrator.enabled': False}))


class SignOutAddressTest(unittest.TestCase):
    def addresses(self, settings):
        """The address that Core sends at sign-out and the one that Keycloak allows."""
        found = objects(settings).values()
        script = object_by_name(found, 'ConfigMap', 'core-scripts-configmap')['data']['register-internal-keycloak.sh']
        realm = json.loads(object_by_name(found, 'ConfigMap', 'keycloak-internal-configmap')['data']['ilm_realm.json'])
        client = next(client for client in realm['clients'] if client['clientId'] == 'ilm')
        return re.search('"postLogoutUrl": "(.*)"', script)[1], client['attributes']['post.logout.redirect.uris']

    def test_empty_keeps_the_address_of_the_ui(self):
        self.assertEqual(('https://ilm.example.invalid/administrator/', '/administrator/'), self.addresses({}))

    def test_core_and_keycloak_take_the_same_address(self):
        address = 'https://ilm-ui.example.com/'
        self.assertEqual((address, address), self.addresses({UI: False, SIGN_OUT: address}))


class GatewayCheckTest(ValueChecksTest):
    def test_ingress_needs_the_gateway(self):
        for settings in ({}, {'ingress.class': 'traefik'}):
            with self.subTest(settings=settings):
                self.assert_refused({GATEWAY: False, 'ingress.enabled': True, **settings},
                                    'ingress.enabled (true) requires global.apiGateway.enabled', 'gatewayApi.enabled',
                                    ROUTES_PAGE)


if __name__ == '__main__':
    unittest.main()
