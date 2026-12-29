"""Compare the objects the MCP realm script creates with the realm import the umbrella renders; no Keycloak or cluster is used."""
import copy
import importlib.util
import json
import unittest

from helm_render import chart_path
from test_mcp import GROUP, mcp_values, realm_with

_SPEC = importlib.util.spec_from_file_location(
    'mcp_realm', chart_path('keycloak-internal') / 'scripts' / 'mcp_realm.py')
mcp_realm = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mcp_realm)

HOST = 'ilm.example.invalid'
# The same value as mcp_values(), so that the script's objects can be compared with the rendered realm import.
SECRET = 'SYNTHETIC_MCP_SECRET'


def without_id(entry):
    return {key: value for key, value in entry.items() if key != 'id'}


def normalized(scope):
    """A client scope without IDs, its mappers by name."""
    return {**without_id(scope), 'protocolMappers': sorted((without_id(mapper) for mapper in scope['protocolMappers']),
                                                          key=lambda mapper: mapper['name'])}


def desired(cimd=True, group=None, secret=SECRET):
    return mcp_realm.desired_objects(HOST, secret, cimd, group)


def with_copies(objects, copies):
    """objects with copies of the ilm client's mappers in ilm-mcp-upstream, which enable adds when it plans."""
    return {**objects, 'clientScopes': [
        {**scope, 'protocolMappers': scope['protocolMappers'] + copies} if scope['name'] == 'ilm-mcp-upstream'
        else scope for scope in objects['clientScopes']]}


def typed(policy):
    """An authorization policy of a realm import in the form the Admin API takes."""
    config = policy['config']
    result = {key: policy[key] for key in ('name', 'type', 'logic', 'decisionStrategy')}
    if policy['type'] == 'client':
        return {**result, 'clients': json.loads(config['clients'])}
    return {**result, 'resourceType': config['defaultResourceType'], 'resources': json.loads(config['resources']),
            'scopes': json.loads(config['scopes']), 'policies': json.loads(config['applyPolicies'])}


class McpRealmScript(unittest.TestCase):
    def test_desired_objects_match_the_realm_import(self):
        plain = realm_with(mcp_values(), enabled=False)
        # enable copies the mappers of the realm's own ilm client, as the import copies those of the chart's realm.
        copies = mcp_realm.ilm_claim_mappers(next(client for client in plain['clients'] if client['clientId'] == 'ilm'))

        def added(imported, key, field='name'):
            existing = {entry[field] for entry in plain[key]}
            return [entry for entry in imported[key] if entry[field] not in existing]

        def view(objects):
            return {**objects, 'clientScopes': {scope['name']: normalized(scope) for scope in objects['clientScopes']},
                    'defaultOptionalClientScopes': sorted(objects['defaultOptionalClientScopes'])}

        for group in (None, GROUP):
            for cimd in (True, False):
                with self.subTest(group=group, cimd=cimd):
                    settings = {'cimd': {'enabled': cimd}, **({'delegation': {'group': group}} if group else {})}
                    imported = realm_with(mcp_values(), **settings)
                    clients = {client['clientId']: client for client in added(imported, 'clients', 'clientId')}
                    client = copy.deepcopy(clients['ilm-mcp'])
                    # Keycloak's migration of the imported realm, which says 24.0.2, adds basic to every client and
                    # delegation:client to the realm's default optional scopes.
                    client['defaultClientScopes'].append('basic')
                    policy, permission = map(typed, clients['admin-permissions']['authorizationSettings']['policies'])
                    resources = permission.pop('resources')
                    # The resource of the all-users permission is its type; enable looks the group up by name.
                    self.assertEqual(resources, [imported['groups'][0]['id']] if group else ['Users'])
                    optional = set(imported['defaultOptionalClientScopes']) - set(plain['defaultOptionalClientScopes'])
                    self.assertEqual(view({
                        'clientScopes': added(imported, 'clientScopes'),
                        'client': client,
                        'defaultOptionalClientScopes': [*optional, 'delegation:client'],
                        'clientProfiles': imported['clientProfiles']['profiles'],
                        'clientPolicies': imported['clientPolicies']['policies'],
                        'adminPermissionsEnabled': imported['adminPermissionsEnabled'],
                        'group': imported['groups'][0]['name'] if imported['groups'] else None,
                        'clientPolicy': policy,
                        'permission': permission,
                    }), view(with_copies(desired(cimd, group), copies)))


if __name__ == '__main__':
    unittest.main()
