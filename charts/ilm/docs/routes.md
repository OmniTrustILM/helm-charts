---
sidebar_position: 5
---

# Routes

This page lists every public path of ILM 2.22.0, the Service behind it, and what the edge in front of the platform must do. The edge is whatever ends TLS for the platform's host: an ingress controller, a Gateway API implementation, a reverse proxy or a load balancer.

By default Kong, the platform's API gateway, does the routing, and the edge sends everything to `api-gateway-service:8000`. With `global.apiGateway.enabled: false` there is no Kong: the routes are yours, and this page is the contract. The built-in Ingress (`ingress.enabled`) needs Kong, because an Ingress has no standard way to rewrite paths.

The page uses the Service names and ports of the chart's default values. The operator publishes the same paths, but its Services have other names; `kubectl get services` lists them.

## Route table

A path matches itself and everything below it: `/api` matches `/api` and `/api/v1`, but not `/apix`. "Exactly" means the path alone. When two paths match, the longer one wins. Where the path at the backend differs, replace the matched part and keep the rest and the query: `/login/x?y=1` reaches Core as `/api/login/x?y=1`.

- **Mandatory**: every installation needs the route.
- **Optional**: the platform works without it; the last column says who uses it.
- **Conditional**: the route is needed while the named part is on. Leave it out when the part is off.

| Public path | Backend | Path at the backend | Needed | Why, and what the edge does |
|---|---|---|---|---|
| `/api` | `core-service:8080` | unchanged | Mandatory | The API of the platform, sign-in and sign-out, and the protocols ACME, CMP, SCEP and TSP. Forward the client certificate header here. |
| `/login` | `core-service:8080` | `/api/login` | Optional | An older sign-in address. The UI does not call it. Keep it for older clients and bookmarks. |
| `/logout` | `core-service:8080` | `/api/logout` | Optional | An older sign-out address. The UI signs out at `/api/logout` unless `feAdministrator.url.logout` names this one. |
| `/.well-known/est` | `core-service:8080` | `/api/v1/protocols/.well-known/est` | Optional | EST clients, which expect this path (RFC 7030). Allow `GET` and `POST` only, turn off buffering of requests and responses, and forward the client certificate header. |
| `/.well-known/oauth-protected-resource/api` | `core-service:8080` | `/api/.well-known/oauth-protected-resource/api` | Optional | OAuth clients that call the API and look up its identity provider (RFC 9728). |
| `/administrator` | `fe-administrator-service:8080` | `/` | Conditional: the UI, `global.feAdministrator.enabled` | The administrator interface. |
| `/kc` | `keycloak-internal-service:8080` | unchanged | Conditional: the bundled Keycloak, `global.keycloak.enabled` | Browsers sign in here, and the admin console is here. |
| `/mq/` | `messaging-service:15672` | unchanged | Conditional: the bundled RabbitMQ with `global.messaging.remoteAccess` | The management interface of RabbitMQ and its API. From 2.22.0 RabbitMQ serves them under `/mq` itself, so do not remove the prefix. |
| exactly `/mq` | `messaging-service:15672` | `/` | Conditional: the bundled RabbitMQ with `global.messaging.remoteAccess` | RabbitMQ answers `/` with a redirect to `/mq/`. An edge can also send this redirect itself. |
| `/mcp` | `mcp-server-service:8080` | unchanged | Conditional: the MCP server, `global.mcp.enabled` | The MCP endpoint, see [MCP](#mcp). |
| `/.well-known/oauth-protected-resource/mcp` | `mcp-server-service:8080` | unchanged | Conditional: the MCP server, `global.mcp.enabled` | MCP clients look up the identity provider here, see [MCP](#mcp). |
| exactly `/.well-known/oauth-protected-resource` | `mcp-server-service:8080` | unchanged | Conditional: the MCP server, `global.mcp.enabled` | The same, for clients that ask at the root, see [MCP](#mcp). |

Every other path, `/` included, has no backend: answer `404`.

## What the edge must do on every route

The last column says what is left to the edge while Kong is on.

| # | Requirement | Why | With Kong |
|---|---|---|---|
| 1 | Route the paths of the table and rewrite those that differ at the backend. | The backends listen on other paths. | Kong does it |
| 2 | Pass the original `Host`. Set `X-Forwarded-Proto`, `X-Forwarded-Host` and `X-Forwarded-Port` to the public values, and replace what the client sent. | Core and Keycloak build redirect addresses from them. | The edge, and `apiGateway.trustedIps` must contain the edge's addresses; otherwise Kong replaces the values with its own and sign-in redirects to port 8000 |
| 3 | Remove every client certificate header that the caller sent, on every request. Set the header only from the TLS handshake, under the one name Core reads (`global.auth.header.certificate`, by default `ssl-client-cert`). | The header is the identity of the caller. | The edge |
| 4 | Never send the client certificate header to MCP. | MCP works with tokens. | Kong does it |
| 5 | Ask for a client certificate, accept a connection without one, and refuse an invalid one. | Users with a certificate, users of OIDC and EST clients share the host. Not needed when nobody uses client certificates. | The edge |
| 6 | Allow a request header as large as your largest client certificate. | Core accepts 64 KB of headers. | The edge; Kong refuses a header of more than about 8 KB |
| 7 | Set a limit for the size of a request body on purpose. | The routes set none. | The edge; Kong keeps large bodies in its ephemeral volume, `apiGateway.volumes.ephemeral`, 10 MiB by default, and larger uploads fail |
| 8 | Do not buffer EST requests and responses, nor MCP responses. | They stream. | Both; Kong does not buffer them |
| 9 | Allow at least 60 seconds without data. | A shorter limit cuts off answers that arrive today. | Both; Kong allows 60 seconds |
| 10 | On `/.well-known/est`, allow `GET` and `POST` only. | EST uses no other method. | Kong does it |
| 11 | Send CORS headers only when the UI is served from another origin. Then allow that origin by name, with credentials, on `/api`, and set `global.feAdministrator.postLogoutUrl` to the address after sign-out. | Browsers refuse the calls of the UI otherwise. | The edge, or Kong with `apiGateway.cors.enabled` and the origin of the UI in `apiGateway.cors.origins`, which allows every origin by default. Kong then sends the headers on all routes |

[Client certificate authentication](https://docs.otilm.com/docs/certificate-key/installation-guide/deployment/client-certificate-authentication) describes requirements 3 and 5 for the common TLS terminators, and [EST deployment and security](https://docs.otilm.com/docs/certificate-key/protocols/est/deployment-security) what EST needs in addition.

Two things that Kong does are not part of the contract. It compares prefixes as plain text, so `/apix` also reaches Core, and it answers for every host name. It also adds the headers `X-Forwarded-Path` and `X-Forwarded-Prefix`.

## Examples

The examples use the host `ilm.example.com`, the TLS Secret `ilm-tls` and the header `ssl-client-cert`. Replace them with your own, and create the objects in the namespace of the platform. Leave out the rules of the parts that are off, and add the [MCP](#mcp) rule when MCP is on.

They accept no client certificates, so they remove the header from every request. **When the edge passes on client certificates, it must first remove the caller's header and then set it from the TLS handshake, before the routes to Core. A filter of the route that removes the header would also remove the one the edge has set.** The note after each example says what to change.

The limits (requirements 6, 7 and 9) are settings of the edge and not part of the examples.

### Kong behind an edge

Everything goes to Kong, and Kong routes. Tell Kong which addresses to trust. Use the smallest range that holds the edge, because Kong believes the forwarded headers of every caller in it:

```yaml
apiGateway:
  trustedIps: "192.0.2.10/32"
```

The route, here with Gateway API:

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: ilm
spec:
  parentRefs:
    - name: ilm-edge
      sectionName: https
  hostnames:
    - ilm.example.com
  rules:
    - matches:
        - path: {type: PathPrefix, value: /}
      filters:
        - {type: RequestHeaderModifier, requestHeaderModifier: {remove: [ssl-client-cert]}}
      backendRefs:
        - {name: api-gateway-service, port: 8000}
```

The `Gateway` is the one of the next example. To pass on client certificates, configure them at the listener and remove the filter.

### Gateway API without Kong

The class and the port of the `Gateway` depend on the implementation. A cluster often has a shared `Gateway` already; then create only the `HTTPRoute`, with the name and namespace of that `Gateway` in `parentRefs` and the name of its HTTPS listener in `sectionName`. Without `sectionName` the route can also attach to a listener for plain HTTP.

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: ilm-edge
spec:
  gatewayClassName: traefik
  listeners:
    - name: https
      protocol: HTTPS
      port: 8443
      hostname: ilm.example.com
      tls:
        certificateRefs:
          - name: ilm-tls
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: ilm
spec:
  parentRefs:
    - name: ilm-edge
      sectionName: https
  hostnames:
    - ilm.example.com
  rules:
    - matches:
        - path: {type: PathPrefix, value: /api}
      filters:
        - {type: RequestHeaderModifier, requestHeaderModifier: {remove: [ssl-client-cert]}}
      backendRefs:
        - {name: core-service, port: 8080}
    - matches:
        - path: {type: PathPrefix, value: /login}
      filters:
        - {type: RequestHeaderModifier, requestHeaderModifier: {remove: [ssl-client-cert]}}
        - type: URLRewrite
          urlRewrite: {path: {type: ReplacePrefixMatch, replacePrefixMatch: /api/login}}
      backendRefs:
        - {name: core-service, port: 8080}
    - matches:
        - path: {type: PathPrefix, value: /logout}
      filters:
        - {type: RequestHeaderModifier, requestHeaderModifier: {remove: [ssl-client-cert]}}
        - type: URLRewrite
          urlRewrite: {path: {type: ReplacePrefixMatch, replacePrefixMatch: /api/logout}}
      backendRefs:
        - {name: core-service, port: 8080}
    # One rule for each method: a rule that replaces a prefix can have only one match.
    - matches:
        - path: {type: PathPrefix, value: /.well-known/est}
          method: GET
      filters:
        - {type: RequestHeaderModifier, requestHeaderModifier: {remove: [ssl-client-cert]}}
        - type: URLRewrite
          urlRewrite: {path: {type: ReplacePrefixMatch, replacePrefixMatch: /api/v1/protocols/.well-known/est}}
      backendRefs:
        - {name: core-service, port: 8080}
    - matches:
        - path: {type: PathPrefix, value: /.well-known/est}
          method: POST
      filters:
        - {type: RequestHeaderModifier, requestHeaderModifier: {remove: [ssl-client-cert]}}
        - type: URLRewrite
          urlRewrite: {path: {type: ReplacePrefixMatch, replacePrefixMatch: /api/v1/protocols/.well-known/est}}
      backendRefs:
        - {name: core-service, port: 8080}
    - matches:
        - path: {type: PathPrefix, value: /.well-known/oauth-protected-resource/api}
      filters:
        - {type: RequestHeaderModifier, requestHeaderModifier: {remove: [ssl-client-cert]}}
        - type: URLRewrite
          urlRewrite: {path: {type: ReplacePrefixMatch, replacePrefixMatch: /api/.well-known/oauth-protected-resource/api}}
      backendRefs:
        - {name: core-service, port: 8080}
    # The UI
    - matches:
        - path: {type: PathPrefix, value: /administrator}
      filters:
        - {type: RequestHeaderModifier, requestHeaderModifier: {remove: [ssl-client-cert]}}
        - type: URLRewrite
          urlRewrite: {path: {type: ReplacePrefixMatch, replacePrefixMatch: /}}
      backendRefs:
        - {name: fe-administrator-service, port: 8080}
    # The bundled Keycloak
    - matches:
        - path: {type: PathPrefix, value: /kc}
      filters:
        - {type: RequestHeaderModifier, requestHeaderModifier: {remove: [ssl-client-cert]}}
      backendRefs:
        - {name: keycloak-internal-service, port: 8080}
    # RabbitMQ management
    - matches:
        - path: {type: Exact, value: /mq}
      filters:
        - {type: RequestHeaderModifier, requestHeaderModifier: {remove: [ssl-client-cert]}}
        - type: URLRewrite
          urlRewrite: {path: {type: ReplaceFullPath, replaceFullPath: /}}
      backendRefs:
        - {name: messaging-service, port: 15672}
    - matches:
        - path: {type: PathPrefix, value: /mq/}
      filters:
        - {type: RequestHeaderModifier, requestHeaderModifier: {remove: [ssl-client-cert]}}
      backendRefs:
        - {name: messaging-service, port: 15672}
```

Gateway API has no standard way to ask for an optional client certificate and pass it on in a header. It needs settings of your implementation, which must also remove the caller's header (requirement 3). When it does both, remove the `RequestHeaderModifier` filters from the rules to `core-service`. Never remove the one of the MCP rule. With Traefik, the middlewares of the next example do it.

### Traefik `IngressRoute` without Kong

```yaml
apiVersion: traefik.io/v1alpha1
kind: Middleware
metadata: {name: clear-client-certificate}
spec:
  headers:
    customRequestHeaders:
      ssl-client-cert: ""
      X-Forwarded-Tls-Client-Cert: ""
---
apiVersion: traefik.io/v1alpha1
kind: Middleware
metadata: {name: add-api}
spec: {addPrefix: {prefix: /api}}
---
apiVersion: traefik.io/v1alpha1
kind: Middleware
metadata: {name: rewrite-est}
spec: {replacePathRegex: {regex: "^/\\.well-known/est(.*)", replacement: "/api/v1/protocols/.well-known/est$1"}}
---
apiVersion: traefik.io/v1alpha1
kind: Middleware
metadata: {name: strip-administrator}
spec: {stripPrefix: {prefixes: [/administrator]}}
---
apiVersion: traefik.io/v1alpha1
kind: Middleware
metadata: {name: root}
spec: {replacePath: {path: /}}
---
apiVersion: traefik.io/v1alpha1
kind: IngressRoute
metadata: {name: ilm}
spec:
  entryPoints: [websecure]
  tls: {secretName: ilm-tls}
  routes:
    - kind: Rule
      match: Host(`ilm.example.com`) && PathPrefix(`/api`)
      middlewares: [{name: clear-client-certificate}]
      services: [{name: core-service, port: 8080}]
    - kind: Rule
      match: Host(`ilm.example.com`) && (PathPrefix(`/login`) || PathPrefix(`/logout`) || PathPrefix(`/.well-known/oauth-protected-resource/api`))
      middlewares: [{name: clear-client-certificate}, {name: add-api}]
      services: [{name: core-service, port: 8080}]
    - kind: Rule
      match: Host(`ilm.example.com`) && PathPrefix(`/.well-known/est`) && (Method(`GET`) || Method(`POST`))
      middlewares: [{name: clear-client-certificate}, {name: rewrite-est}]
      services: [{name: core-service, port: 8080}]
    # The UI
    - kind: Rule
      match: Host(`ilm.example.com`) && PathPrefix(`/administrator`)
      middlewares: [{name: clear-client-certificate}, {name: strip-administrator}]
      services: [{name: fe-administrator-service, port: 8080}]
    # The bundled Keycloak
    - kind: Rule
      match: Host(`ilm.example.com`) && PathPrefix(`/kc`)
      middlewares: [{name: clear-client-certificate}]
      services: [{name: keycloak-internal-service, port: 8080}]
    # RabbitMQ management
    - kind: Rule
      match: Host(`ilm.example.com`) && Path(`/mq`)
      middlewares: [{name: clear-client-certificate}, {name: root}]
      services: [{name: messaging-service, port: 15672}]
    - kind: Rule
      match: Host(`ilm.example.com`) && PathPrefix(`/mq/`)
      middlewares: [{name: clear-client-certificate}]
      services: [{name: messaging-service, port: 15672}]
```

Traefik also compares prefixes as plain text. It buffers nothing unless you add its `buffering` middleware, and sets the `X-Forwarded-*` headers of requirement 2 itself.

To pass on client certificates, follow [the Traefik part of client certificate authentication](https://docs.otilm.com/docs/certificate-key/installation-guide/deployment/client-certificate-authentication#traefik): it adds a `TLSOption`, a middleware that sets the header, which goes right after `clear-client-certificate` on every route to `core-service`, and the name of the header in Core.

## MCP

With `global.mcp.enabled: true`, the MCP server has three paths of its own. All of them keep the path and the `Host`, because MCP checks tokens against its public address.

- `/mcp` is the endpoint. Its responses can be event streams, so the edge must not buffer them. Gateway API has no setting for it, and Traefik does not buffer; with NGINX, set `proxy_buffering off`.
- `/.well-known/oauth-protected-resource/mcp` and exactly `/.well-known/oauth-protected-resource` describe the identity provider to MCP clients. `/.well-known/oauth-protected-resource/api` belongs to Core.
- The client certificate header is removed on all three, under the name that your edge sets.

The rule for the `HTTPRoute`:

```yaml
    - matches:
        - path: {type: PathPrefix, value: /mcp}
        - path: {type: PathPrefix, value: /.well-known/oauth-protected-resource/mcp}
        - path: {type: Exact, value: /.well-known/oauth-protected-resource}
      filters:
        - {type: RequestHeaderModifier, requestHeaderModifier: {remove: [ssl-client-cert]}}
      backendRefs:
        - {name: mcp-server-service, port: 8080}
```

The route for the `IngressRoute`. Add no middleware that sets the certificate header here:

```yaml
    - kind: Rule
      match: Host(`ilm.example.com`) && (PathPrefix(`/mcp`) || PathPrefix(`/.well-known/oauth-protected-resource/mcp`) || Path(`/.well-known/oauth-protected-resource`))
      middlewares: [{name: clear-client-certificate}]
      services: [{name: mcp-server-service, port: 8080}]
```

With `mcpServer.networkPolicy.enabled: true`, MCP accepts connections from Kong's pods only. Without Kong, let the pods of your edge in instead:

```yaml
mcpServer:
  networkPolicy:
    enabled: true
    ingress:
      - namespaceSelector: {matchLabels: {kubernetes.io/metadata.name: traefik}}
        podSelector: {matchLabels: {app.kubernetes.io/name: traefik}}
```

## During a messaging migration

A migration of the messaging, for example the [drain procedure](./upgrading.md#drain-procedure), waits until the queues are empty, so nothing may add messages in the meantime. With Kong, scaling Kong to zero stops the traffic from outside. Without Kong, neither the chart nor the operator can do this for you: stop the routes at your edge.

1. Before the migration, remove or disable the routes to `core-service` and `mcp-server-service`. MCP calls Core inside the cluster, so its routes count too. The routes to the UI, Keycloak and RabbitMQ management can stay.
2. Check that `https://<host>/api` no longer reaches Core.
3. Migrate. While requests keep coming in, the queues may never drain.
4. Put the routes back.
