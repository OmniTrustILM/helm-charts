---
sidebar_position: 3
---

# Upgrading

:::warning[Before upgrading]
Before upgrading, make sure you have backed up your configuration, trusted certificates and data to be able to restore the platform in case of any issues.

Never downgrade the platform version, as it may cause data loss or other issues. Be sure that you are upgrading to higher version of the Helm chart.
:::

:::info[Upgrade vs Install]
Platform can be installed from scratch anytime when you have a backup of your database and configuration. New installation through the Helm chart will deploy new environment connecting to the same database. You can install multiple instances of the platform in different clusters and infrastructures with the same database.
:::

The following contains important information and instructions about upgrading Helm charts.

Upgrading Helm chart is done by running the `helm upgrade` command. The command upgrades the platform to the specified version. The command can be used to upgrade the platform to the same version with changed parameters.

## Moving credentials to existing Secrets

Before selecting an `existingSecret` option, create the complete credential bundle in the release namespace under a new name that differs from the chart-managed Secret. For example, Core's `core.database.existingSecret` must not be `core-secret`, and the shared `global.messaging.existingSecret` must not be `messaging-secret`. The same rule applies to each component's generated Secret name and to standalone messaging bundles.

Then update the corresponding references and upgrade using the selected fixed chart version. Selecting an external reference removes the generated credential Secret from the chart. Helm can delete that previously managed resource during upgrade, so pointing the reference back to its old name would leave the workload without credentials. Charts reject these name collisions; an existing Secret is not a request to retain the previous chart-managed resource.

## MCP on an existing installation

Keycloak imports the realm, and MCP's objects with it, only when it creates the realm. On an existing installation, add the objects with [`mcp_realm.py`](https://github.com/OmniTrustILM/keycloak-optimized/tree/main/deploy/charts/keycloak-internal/scripts/mcp_realm.py) `enable` before switching MCP on in `managed` mode, and run `enable` again with the new settings when `global.mcp.delegation.group`, `global.mcp.cimd.enabled` or MCP's client secret changes later. After turning MCP off or switching it to `external` mode, remove the objects with `mcp_realm.py cleanup`. With `keycloakInternal.realmImport.existingSecret` the realm you supply must contain the objects itself.

The script needs Python 3.10 or later with `requests`. It asks for the Keycloak URL, an administrator of the `master` realm and, for `enable`, ILM's public host and MCP's client secret. Its options:

- `--group NAME` (`enable`): let `ilm-mcp` act only for the members of this group, as `global.mcp.delegation.group` does; the group is created when missing.
- `--no-cimd` (`enable`): leave out the client policy `mcp-cimd`, and remove it, as `global.mcp.cimd.enabled: false` does.
- `--dry-run`: print the planned changes and write nothing.
- `--insecure`: disable TLS certificate validation.

`enable` changes nothing and stops with an error when it finds a secret rotation in progress on `ilm-mcp`, which updating the client would clear, or an MCP client scope assigned with the wrong type. Finish or remove the rotation, or change the scope's assigned type in the admin console, then run `enable` again.

Core restarts by itself when managed MCP is switched on or off, and registers the bundled provider again, with or without `ilm-mcp` as its allowed delegate. That registration replaces the whole configuration of the `internal` provider at every Core start, so delegates or other settings added to it by hand are lost. An installation that manages the provider itself sets `core.registerInternalKeycloak: false`, and Core then never registers it: add `ilm-mcp` to the provider's `allowedDelegates` yourself, with `delegateClaim` set to `client_id`, and remove it again, keeping any other delegates, when MCP is turned off or switched to `external` mode.

:::warning[Keycloak without the cimd feature]
A realm that holds the `mcp-cimd` client profile or policy fails every sign-in with HTTP 500 while Keycloak lacks the `cimd` feature, ILM's own sign-in included. Before moving the bundled Keycloak to an image without `cimd`, run `mcp_realm.py cleanup`, or set `global.mcp.cimd.enabled: false` and run `mcp_realm.py enable --no-cimd`.
:::

Kong's MCP route removes the client certificate header named in `global.auth.header.certificate`, by default `ssl-client-cert`. Kong restarts by itself when you change the name.

## To 2.22.0

The library chart `ilm-lib` is replaced by `chart-lib`, and its helpers are renamed from `ilm-lib.*` to `chart-lib.*`. If templates in your values call these helpers, for example in `additionalEnv` or `initContainers`, rename the calls. The arguments and the output are unchanged.

### Changed values

Values of Core moved, values that had no effect are gone, the Ingress no longer has defaults for ingress-nginx, and the [test certificates](#test-certificates) are no longer the default. This applies to you if you set any key of the table below or `ingress.enabled: true`, in a values file, with `--set` or in a GitOps tool, or if you did not set your own certificates.

With an old key, `helm upgrade` stops before it changes anything, and the error names every old key with its new place or the reason why it was removed:

```text
- at '/image': value must be 'moved to core.image, see https://github.com/OmniTrustILM/helm-charts/blob/main/charts/ilm/docs/upgrading.md#changed-values'
```

The names of the Kubernetes objects and their selectors stay the same.

#### Core has its own chart

Core is now a chart of its own, `core`, which the ILM chart installs as a dependency. Its values moved from the top level to the key `core`.

#### Moved and removed values

| Old key | New key |
|---------|---------|
| `image`, `replicaCount`, `autoscaling`, `workloadType`, `service`, `volumes` | The same key under `core`, for example `core.image` |
| `database`, `messaging`, `trusted`, `registerAdmin`, `registerInternalKeycloak`, `clustering` | The same key under `core` |
| `logging`, `javaOpts`, `platformInstanceId`, `opa`, `curl`, `timeQualityMonitor` | The same key under `core` |
| `initContainers`, `sidecarContainers`, `additionalVolumes`, `additionalVolumeMounts`, `additionalPorts`, `additionalEnv` | The same key under `core` |
| `serviceAccount`, `podLabels`, `podAnnotations`, `podSecurityContext` | The same key under `core` |
| `auth.header.certificate` | `global.auth.header.certificate` |
| `provisioningRabbitMq.enabled` | `global.provisioning.rabbitMq.enabled` |
| `nameOverride`, `fullnameOverride` | The same key under `core` |
| `hostName` | `global.hostName`, see [Host name](#host-name) |
| `httpProxy`, `httpsProxy`, `noProxy` | Removed, they had no effect. Set the proxy with `global.httpProxy`, `global.httpsProxy` and `global.noProxy`, as before |
| `core.autoscaling.minReplicas`, `core.autoscaling.targetCPUUtilizationPercentage` | Removed, they had no effect, see [Autoscaling](#autoscaling) |
| `apiGateway.autoscaling.minReplicas`, `apiGateway.autoscaling.maxReplicas`, `apiGateway.autoscaling.targetCPUUtilizationPercentage` | Removed, they had no effect, see [Autoscaling](#autoscaling) |
| `feAdministrator.autoscaling.minReplicas`, `feAdministrator.autoscaling.maxReplicas`, `feAdministrator.autoscaling.targetCPUUtilizationPercentage` | Removed, they had no effect, see [Autoscaling](#autoscaling) |
| `authService.autoscaling.minReplicas`, `authService.autoscaling.maxReplicas`, `authService.autoscaling.targetCPUUtilizationPercentage` | Removed, they had no effect, see [Autoscaling](#autoscaling) |
| `authOpaPolicies.autoscaling.minReplicas`, `authOpaPolicies.autoscaling.maxReplicas`, `authOpaPolicies.autoscaling.targetCPUUtilizationPercentage` | Removed, they had no effect, see [Autoscaling](#autoscaling) |
| `schedulerService.autoscaling.minReplicas`, `schedulerService.autoscaling.maxReplicas`, `schedulerService.autoscaling.targetCPUUtilizationPercentage` | Removed, they had no effect, see [Autoscaling](#autoscaling) |
| `messagingService.autoscaling.minReplicas`, `messagingService.autoscaling.maxReplicas`, `messagingService.autoscaling.targetCPUUtilizationPercentage` | Removed, they had no effect, see [Autoscaling](#autoscaling) |
| `provisioningRabbitMq.autoscaling.minReplicas`, `provisioningRabbitMq.autoscaling.maxReplicas`, `provisioningRabbitMq.autoscaling.targetCPUUtilizationPercentage` | Removed, they had no effect, see [Autoscaling](#autoscaling) |
| `pgBouncer.autoscaling.minReplicas`, `pgBouncer.autoscaling.maxReplicas`, `pgBouncer.autoscaling.targetCPUUtilizationPercentage` | Removed, they had no effect, see [Autoscaling](#autoscaling) |
| `keycloakInternal.autoscaling.minReplicas`, `keycloakInternal.autoscaling.maxReplicas`, `keycloakInternal.autoscaling.targetCPUUtilizationPercentage` | Removed, they had no effect, see [Autoscaling](#autoscaling) |
| `apiGateway.config.default` | Removed, it had no effect |
| `feAdministrator.url.base` | Removed, it had no effect. The gateway serves the UI under `apiGateway.backend.fe.service.baseUrl` |
| `tags` | Removed, see [Dependency tags](#dependency-tags) |
| `utilsService` | Removed, see [Utils Service is removed](#utils-service-is-removed) |
| `ilm-lib` | Removed, the library chart is `chart-lib` now |
| `ingress.class`, `ingress.annotations` | Stay, but have no default any more, see [Ingress](#ingress) |
| `authService.service.port` | Stays. Set `core.platform.authService.port` to the same value |
| `authOpaPolicies.service.port` | Stays. Set `core.platform.authOpaPolicies.port` to the same value |
| `schedulerService.service.port` | Stays. Set `core.platform.schedulerService.port` to the same value |
| `provisioningRabbitMq.service.port` | Stays. Set `core.platform.provisioningRabbitMq.port` to the same value |
| `keycloakInternal.service.port` | Stays. Set `core.platform.keycloakInternal.port` to the same value |
| `provisioningRabbitMq.bootstrap.security.enabled` | Stays. Set `core.platform.provisioningRabbitMq.securityEnabled` to the same value |

The keys that have to be set in two places need it only if you change their default. The chart stops with an error when the two values differ.

The chart also refuses these settings now:

- **Unknown keys at the top level**, such as a misspelled key or the key of a chart that ILM does not contain. If you keep YAML anchors in a top-level key of their own, start its name with `x-`, for example `x-images`.
- **`global.keycloak.enabled: true` with an empty `global.hostName`.**
- **`null` for `global.provisioning.rabbitMq.enabled` or a block around it.** Helm then installs the bundled provisioning service. Set it to `true` or `false`.

#### Host name

`global.hostName` is the only host name of the chart. The top-level `hostName` is gone, and so is its default `ilm.local`.

- With `ingress.enabled: true`, `global.hostName` is required. The converter writes `ilm.local` there when your file has no host name.
- If your file has both keys, `global.hostName` stays, as it was used before.
- **MCP server.** If you set `mcpServer.hostName`, but not `global.hostName`, the MCP server gets the former top-level value after the conversion, or `ilm.local` if the Ingress is on and you had set none, because its chart reads `global.hostName` first. To keep its address, set `mcpServer.security.resource` to it, for example `https://mcp.example.com/mcp`. This applies only to `global.mcp.identity.mode: external`, because the mode `managed` needed `global.hostName` before, too.

#### Autoscaling

The charts of the platform never created an autoscaler, so the limits in their `autoscaling` blocks had no effect. Only the switch is left: `autoscaling.enabled: true` leaves the number of replicas out of the workload, so that an autoscaler of your own can control it. If you have one, keep the switch on. Its limits belong in the autoscaler itself.

Core also keeps `core.autoscaling.maxReplicas`. Set it to the highest number of replicas of your autoscaler, because the chart checks with it whether Core can run more than one replica.

#### Node placement

`nodeSelector`, `tolerations` and `affinity` now work. Before, some charts had these keys and ignored them.

- Under the key of a component, for example `core.nodeSelector` or `messagingService.tolerations`, they apply to the pods of that component.
- At the top level, they apply only to the two jobs that register the administrator and the connectors.

If your values already contain one of these keys, it takes effect with the upgrade. Check that the chosen nodes exist and, for a component with a persistent volume such as the bundled RabbitMQ, that the volume can be used there. Otherwise the pod stays pending.

#### Dependency tags

The key `tags` is refused. Setting a tag to `false` had no effect for an optional component. For the others, it stopped the chart with an error or left out a part that ILM needs. To switch off an optional component, use its own key, for example `commonCredentialProvider.enabled: false`. The authentication service, the OPA policies and the scheduler are always installed. The gateway and the UI have [switches of their own](#new-switches).

#### Ingress

This applies to you if you set `ingress.enabled: true`. The chart had the class `nginx` and six annotations for ingress-nginx as defaults, also for other controllers. ingress-nginx is retired, so the defaults are gone:

- `ingress.class` is required. Set it to the name of the `IngressClass` of your controller.
- With `ingress.class: nginx`, the chart stops until `ingress.annotations` has each of the six annotations. Without them, ingress-nginx would no longer ask for the client certificate. To leave an annotation out, set it to an empty text.

The converter adds the former defaults that your file does not set. To add them by hand, copy them:

```yaml
ingress:
  class: nginx
  annotations:
    nginx.ingress.kubernetes.io/backend-protocol: "HTTP"
    nginx.ingress.kubernetes.io/auth-tls-verify-client: "optional"
    nginx.ingress.kubernetes.io/auth-tls-secret: "{{ .Release.Namespace }}/trusted-certificates"
    nginx.ingress.kubernetes.io/auth-tls-verify-depth: "3"
    nginx.ingress.kubernetes.io/auth-tls-pass-certificate-to-upstream: "true"
    nginx.ingress.kubernetes.io/proxy-buffer-size: "256k"
```

Check these points before the upgrade:

- **The class must exist.** The chart now writes the class to `spec.ingressClassName` and no longer to the annotation `kubernetes.io/ingress.class`. A controller finds the Ingress by an `IngressClass` object of that name, which the annotation did not need. List them with `kubectl get ingressclass`.
- **ingress-nginx with another class name**, for example `nginx-internal`, needs the six annotations too, but the chart cannot see that. Convert the file, or add them by hand.
- **Another controller** needs the six annotations only if it reads the settings of ingress-nginx, as the ingress-nginx provider of Traefik does. Otherwise you can remove them.
- **Remove `kubernetes.io/ingress.class` from `ingress.annotations`** if you set it there, and set `ingress.class` to its value. Kubernetes refuses a new Ingress in which the two differ.
- **Several values files.** The converter adds the defaults to each file that has `ingress.enabled: true`. If another file sets the class, an annotation or the [host name](#host-name), remove the added ones that would win over it.

The Ingress object stays, only its class moves. After the upgrade, check the class and the address:

```bash
kubectl get ingress --namespace <namespace>
```

#### Test certificates

The chart had a test CA (`Dummy Root CA`) as the default of the trusted certificates, and the certificate of a test administrator as the default of `registerAdmin.admin.certificate`. Their private keys are public, so the defaults are gone. This applies to you if your values leave one of them out, or contain one of these two certificates.

The chart now stops with an error that names the key, unless you set:

- the CA certificates that you trust, in `global.trusted.certificates` or `core.trusted.certificates`,
- the certificate of your administrator in `core.registerAdmin.admin.certificate`. This is not needed with `core.registerAdmin.source: generated` or `core.registerAdmin.enabled: false`.

If you never set them, your installation trusts the test CA, and anyone who can reach it can sign in as the test administrator. The chart does not change or remove an administrator that is already registered, so register a new one with the upgrade. This also works if no administrator can sign in now:

1. Set `global.trusted.certificates` to your CA certificates, without the test CA. Remove the test CA also from `trusted.certificates` of every component.
2. Set `core.registerAdmin.admin.certificate` to your own certificate, and `core.registerAdmin.admin.username` to a user name that does not exist yet. If you set `global.admin.username`, change that one instead, because it takes precedence. If your values turned the registration off or changed its source, set `core.registerAdmin.enabled: true` and `core.registerAdmin.source: external` again, otherwise Core does not register this certificate.
3. Upgrade. Core registers the new administrator with the role `superadmin`, and the test administrator can no longer sign in with the test certificate.
4. Sign in with your own certificate and delete the test administrator, by default `ilm-admin`.

For a demo or for development, keep the test certificates with one switch. It uses them only where you set no certificate:

```yaml
core:
  demo:
    enabled: true
```

The converter does not add a certificate or the switch. It prints a warning when the file has neither. Ignore the warning if you pass the certificate in another way, for example with `--set-file`.

#### Trusted certificates of the components

If you set the trusted certificates only under `core.trusted.certificates`, the other components did not get them. Without them, the authentication service refuses a sign-in with a client certificate of your own CA. Now each component that has no trusted certificates of its own reads the Secret `trusted-certificates` of the platform: the authentication service, Keycloak, the MCP server, and the connectors CT logs, External authority, HashiCorp Vault, OTPKI, PyADCS and Timestamp formatting.

Nothing changes if you set `global.trusted.certificates`. Otherwise, check these points:

- **Public CAs.** The authentication service and PyADCS then trust only the certificates in your list, and no longer the public CAs of their image. If one of them connects to a server with a public certificate, add its CA to the list.
- **Your own mount or variable.** If you gave a component your CA in another way, remove that setting, because the chart now sets the same path or variable: a mount at `/etc/ssl/certs` from `authService.additionalVolumeMounts`, a mount at `/etc/ssl/certs` or at a file in it from `pyAdcsConnector.additionalVolumeMounts`, and the variable `TRUSTED_CERTIFICATES` from the environment of the MCP server.
- **Changes of the list.** Only Core restarts by itself when you change `core.trusted.certificates`. Restart the other components yourself, or use `global.trusted.certificates`.

To keep the former behavior, set `global.trusted.platformSecret: false`.

#### Global number of replicas

`global.replicaCount: null` is refused, because each chart then used its own default. To use the `replicaCount` of each component, set the global one to an empty text. The converter does not change this value:

```yaml
global:
  replicaCount: ""
```

#### Convert your values

The chart contains a converter. It needs Python 3.9 or later with the package `ruamel.yaml`:

```bash
pip install ruamel.yaml
helm pull oci://hub.omnitrustregistry.com/ilm-helm/ilm --version 2.22.0 --untar
(umask 077; python3 ilm/migrate-values.py old.yaml > new.yaml)
```

A values file can hold passwords, and the converter copies them. `umask 077` creates `new.yaml` readable by its owner only; keep it where the old file is kept.

Convert every file that you pass with `-f`. The converter keeps the order of the keys and your comments. Only the comments of a key that it drops, and a comment behind a key that it rewrites or that becomes empty, such as `core: {} # comment`, are lost. It prints what it moved, copied, added and dropped, and a warning for each value that you have to check by hand, see [Templates in values](#templates-in-values). When a file has a value at the old and at the new place, the one at the new place stays. If that one is empty (`""`, `{}` or null), the old value replaces it. Two maps are merged key by key.

If you pass several files, also check them together, because a key can move to a place that another file already sets, and then the last file wins. For example, the base file sets `global.auth.header.certificate` and the overlay sets `auth.header.certificate`: before, the `global` value of the base file won, and after the conversion the value of the overlay wins.

To list what the converter would change without converting the file, use `--check`. The exit code is 1 when it would change anything. That includes a missing [default of the Ingress](#ingress), a missing [host name](#host-name) and a value that is [set in two places](configurable-parameters.md#values-set-in-two-places) and has no copy yet, also when the value is the default:

```bash
python3 ilm/migrate-values.py --check old.yaml
```

The converter stops with an error when it has to take a key out of a map, or add one to it, and the map contains a merge key (`<<`) or is used in more than one place through a YAML anchor. It also stops when moving a key would put an anchor after its alias. Write the value out, or define the anchor at the top of the file, and run it again. Maps that move as a whole can contain anchors, aliases and merge keys.

Names in `--set` arguments and in the settings of a deployment tool are not in a values file. Ask for their new names with `--paths`:

```bash
python3 ilm/migrate-values.py --paths image.tag,auth.header.certificate
```

```text
image.tag -> core.image.tag
auth.header.certificate -> global.auth.header.certificate
```

With a GitOps tool, change the chart version, the values and every other setting that names a value together. A setting that still has an old name stops the upgrade, and nothing is applied.

Pass the converted file with `-f`. Do not use `--reuse-values` or `--reset-then-reuse-values`: both bring back the values of the installed release with their old keys, and the upgrade stops.

#### Check the result

Render the chart with the converted file. The command fails when an old key is left:

```bash
helm template <release> oci://hub.omnitrustregistry.com/ilm-helm/ilm --version 2.22.0 \
  --namespace <namespace> -f new.yaml > /dev/null
```

If you have the [helm-diff](https://github.com/databus23/helm-diff) plugin, compare with the installed release:

```bash
helm diff upgrade <release> oci://hub.omnitrustregistry.com/ilm-helm/ilm --version 2.22.0 \
  --namespace <namespace> -f new.yaml
```

The move of Core changes only the labels `helm.sh/chart` and `app.kubernetes.io/version` of Core's objects and the `checksum/` annotations of the pods. The other changes in the output come from the new versions in this release, from [placement keys](#node-placement) that had no effect before and from the [trusted certificates of the components](#trusted-certificates-of-the-components). If a setting of yours, for example an image tag or the database host, goes back to a default, a key is not at its new place.

#### Restarts

- Core restarts once during the upgrade.
- Kong restarts once if you had set `auth.header.certificate` and its configuration contains the name of the header. This is so with `global.mcp.enabled: true` or `apiGateway.logging.request: true`. With `global.config.enabled: false`, the configuration contained `ssl-client-cert` instead of your header, because the gateway did not read the old key. It contains your header after the upgrade, so the request log leaves out that header and no longer `ssl-client-cert`.
- Core no longer restarts by itself when you change credentials of the bundled broker under `messagingService.messaging`, for example `corePassword`. Set them under `global.messaging` instead, or restart Core after the change:

  ```bash
  kubectl -n <namespace> rollout restart deployment/core-deployment
  ```

  With `core.workloadType: StatefulSet`, restart `statefulset/core`.

#### Pull secrets

`kubectl.image.pullSecrets` no longer applies to Core's pod. If Core's images need that secret, add it to `core.image.pullSecrets` or `global.image.pullSecrets`.

#### Templates in values

Core's chart renders template text in the values under `core`, and in `global` values such as `global.additionalEnv` for Core's pod. Such a template now sees only the values of Core's chart and `global`:

- The former top-level `hostName` is not there. Use `{{ .Values.global.hostName }}`, or write the value out.
- A reference to a value of another chart, such as `{{ .Values.authService.service.port }}`, stops the upgrade with an error. Write the value out.
- A reference to a value of Core, such as `{{ .Values.image.tag }}`, stays as it is.

In other values, for example `ingress.annotations`, a template that reads a moved key needs the new path: `{{ .Values.core.image.tag }}`.

#### Go back

Back up the database before the upgrade. `helm rollback` returns to the previous chart version and its values, but it does not undo database migrations. If the new Core has already changed the database, restore the backup too. After a rollback, use the old chart version with the old values file, because the old chart does not read the new keys.

### Connector registration no longer fails the release

This applies to you with `registerConnectors: true`, which is the default. The job that registers the connectors was a Helm hook, so a job that could not start or finish failed the installation or the upgrade. It is now an ordinary Job, and Helm reports success without waiting for it.

- **NetworkPolicies:** the job now calls only Core, and Core calls the connectors. If a policy of a connector admits the job, you can remove that rule. The name of the job now ends with a hash that changes with each upgrade, for example `<release>-register-connectors-1a2b3c4d`. If another policy of yours, for example in front of Core, selects the pod by `batch.kubernetes.io/job-name` or `job-name`, select it by this label instead:

  ```yaml
  podSelector:
    matchLabels:
      app.kubernetes.io/component: register-connectors
  ```

- **Result of the registration:** a successful `helm install` or `helm upgrade` no longer tells you that the job is done. The job repeats a failed registration for about 40 minutes, or for about 5 minutes when Core refuses all connectors that are left, for example because another connector has the same kinds. Its log names every connector as registered, already registered or not registered:

  ```bash
  kubectl -n <namespace> logs -l app.kubernetes.io/component=register-connectors --tail=-1
  ```

  Register a missing connector by hand, or run `helm upgrade` again. `Name or address already registered` can also mean that the name belongs to a connector at another address. The next line of the log has the answer of Core.

- **`--wait-for-jobs`:** together with `--wait`, Helm also waits for ordinary Jobs, so the registration can still fail the release. Leave the option out.
- **Job of a failed upgrade:** if an earlier upgrade failed because of the old job, that job can remain. Delete it:

  ```bash
  kubectl -n <namespace> delete job <release>-register-connectors-job --ignore-not-found
  ```

### New switches

No action is needed: the API gateway and the administrator UI stay on by default.

- **`global.feAdministrator.enabled: false`** removes the administrator UI and the route `/administrator` in the API gateway, which restarts once. If you replace the configuration of the gateway with `apiGateway.config.custom`, remove the route there yourself.
- **`global.apiGateway.enabled: false`** removes the API gateway, Kong, and its configuration. Nothing in the chart then routes requests from outside, unless you turn on `gatewayApi.enabled`. Otherwise route the public paths to the services yourself, as [Public Routes](https://docs.otilm.com/docs/certificate-key/installation-guide/deployment/routes) describes, and have the routes ready before you turn the gateway off. The chart refuses `ingress.enabled: true` without the gateway, because an Ingress cannot rewrite paths. If you use `mcpServer.networkPolicy.enabled: true`, set `mcpServer.networkPolicy.ingress` to the pods of your edge.
- **`gatewayApi.enabled: true`** creates an `HTTPRoute` for a Gateway of yours, with or without the API gateway. It is off by default. See [HTTPRoute for the Gateway API](./configurable-parameters.md#httproute-for-the-gateway-api).

The keys `apiGateway.enabled` and `feAdministrator.enabled` have no effect, as before.

#### Address after sign-out

If you serve the UI from another address, set `global.feAdministrator.postLogoutUrl` to the address where users land after sign-out. Core registers it in the OAuth2 provider `internal`, and the bundled Keycloak refuses an address that its client does not allow.

A new installation needs only the setting. Keycloak imports its realm only once, so on a running installation:

1. Open the client `ilm` of the realm `ILM` in the Keycloak administration console and add the new address to **Valid post logout redirect URIs**.
2. Run `helm upgrade` with the setting. Core restarts and registers the address.
3. Remove the old address from the client.

With `core.registerInternalKeycloak: false`, also change the **Post Logout Url** of the provider in ILM yourself. With `keycloakInternal.realmImport.existingSecret`, the realm that you supply must allow the address.

### RabbitMQ management under `/mq`

This applies to you with `global.messaging.remoteAccess: true` and the bundled RabbitMQ. RabbitMQ now serves its management interface under `/mq` itself, and the API gateway no longer removes this prefix.

- The public address, `https://<host>/mq/`, stays the same. Inside the cluster it changes from `http://messaging-service:15672/` to `http://messaging-service:15672/mq/`. Change it in your own scripts and monitoring.
- RabbitMQ and the API gateway restart once during the upgrade.

### New connector versions

This applies to the Cryptosense, CT logs, email notification, external authority, HashiCorp Vault, keystore, PyADCS, software cryptography, timestamp formatting, webhook notification and X.509 compliance connectors, if you enable them. Check these values before the upgrade, and pass your values with `-f`, not with `--reuse-values`:

- **Image tags:** remove `image.tag` and `image.digest` of these connectors if you did not set them on purpose. Otherwise the old version keeps running.
- **Autoscaling:** the `autoscaling` values of these connectors have no effect any more. They never created an autoscaler. The chart now always sets the number of replicas. If you have an autoscaler of your own, remove it and set the number of replicas that you need before you upgrade. Otherwise the upgrade scales the connector down to `global.replicaCount`, which is 1 by default and applies to every component. To set the number for one connector, set `global.replicaCount` to `""` and use the `replicaCount` of the connector. The other components then use their own `replicaCount` too, so set it for each one that needs more than one replica.
- **Mounted files:** the home directory in the images of the Cryptosense, keystore and X.509 compliance connectors changed from `/opt/czertainly` to `/opt/<connector>`, for example `/opt/keystore-entity-provider`. If you mount files there, change the path. If you mount a properties file for the Cryptosense or keystore connector, mount it as `/etc/<connector>/<connector>.properties`, for example `/etc/cryptosense-discovery-provider/cryptosense-discovery-provider.properties`. The connector ignores a file at the old path.

Some connectors need more:

- **Cryptosense:** wait until running discoveries have finished. If you use a self-hosted Analyzer, set the URL of its API in `cryptosenseDiscoveryProvider.analyzer.allowedUrls`. Otherwise the connector refuses every discovery with it. Your value replaces the default, so if you also use `https://analyzer.cryptosense.com/api/v2`, list both URLs, separated by a comma. See [Upgrade to 1.5.0](https://github.com/OmniTrustILM/cryptosense-discovery-provider/blob/main/docs/site/operations.md#upgrade-to-150) of the connector.
- **CT logs:** wait until running discoveries have finished. With the SSL mode `verify-ca` and no root certificate, the connector now also checks the host name of the database. See [Upgrade to 1.1.0](https://github.com/OmniTrustILM/ct-logs-discovery-provider/blob/main/docs/site/operations.md#upgrade-to-110) of the connector.
- **HashiCorp Vault:** wait until running discoveries have finished. Versions before 1.3.0 can write the role ID and the secret ID of AppRole to the log. If you use AppRole, replace the secret IDs after the upgrade, and delete old logs or restrict the access to them.
- **Keystore:** if you mount a `known_hosts` file, mount it at `/opt/keystore-entity-provider/.ssh/known_hosts`. At the old path the connector does not find it, and accepts any host key. Do not add, renew or remove certificates in keystores until the upgrade is complete.
- **PyADCS:** wait until running discoveries have finished. The connector refuses NTLM connections to Windows servers that do not offer 128-bit encryption. Windows offers it by default. For an old server that cannot, set the environment variable `NTLM_ALLOW_WEAK_KEYS` to `"1"`, with the quotes, in `pyAdcsConnector.additionalEnv.variables` until the server is updated. If you mount a volume over `/etc/ssl/certs` that contains your own `pyadcs-trusted-cas.crt`, and set no `trusted.certificates`, set `REQUESTS_CA_BUNDLE` to `/etc/ssl/certs/pyadcs-trusted-cas.crt` in the same place. The chart no longer sets it for such a volume, and connections over HTTPS to a server with a private CA fail without it.
- **Timestamp formatting:** `logging.level`, `nodeSelector`, `tolerations` and `affinity` of `timestampFormattingConnector` had no effect before and now apply. The default log level is `INFO`. Before, the connector logged the content of every request.
- **X.509 compliance:** certificates with internationalized domain names can get another result. See [Upgrade to 1.4.0](https://github.com/OmniTrustILM/x509-compliance-provider/blob/main/docs/site/operations.md#upgrade-to-140) of the connector.

### Helm 4 upgrade from a version before 2.20.0

If you upgrade with Helm 4 from a version before 2.20.0 directly to 2.22.0, and the software cryptography provider or the network discovery provider is enabled, `helm upgrade` can stop with the message `spec.strategy.rollingUpdate: Forbidden`. The steps of the versions in between, such as [To 2.21.0](#to-2210), still apply. Change the strategy of the deployments that you have, and repeat the upgrade:

```bash
kubectl -n <namespace> patch deployment software-cryptography-provider-deployment --type=json \
  -p '[{"op":"replace","path":"/spec/strategy","value":{"type":"Recreate"}}]'
kubectl -n <namespace> patch deployment network-discovery-provider-deployment --type=json \
  -p '[{"op":"replace","path":"/spec/strategy","value":{"type":"Recreate"}}]'
```

### EJBCA NG connector removed

This applies with `ejbcaNgConnector.enabled: true`. The chart no longer contains the EJBCA NG connector 1.x. `helm upgrade` stops with an error and changes nothing until you set `ejbcaNgConnector.enabled: false`. The upgrade then deletes the running 1.x connector. Its database tables and everything you configured with it in ILM stay, but its authorities, RA profiles and discoveries do not work without the connector.

Version 2.x has its own chart and operator manifest, and cannot replace 1.x in place. Choose one of the two ways:

**Move to 2.x.** Version 2.x needs ILM 2.21.0 or later, so upgrade the platform to 2.21.0 first if it is older. Then, before the upgrade to 2.22.0:

1. Install 2.x next to the 1.x connector, with Helm or the operator, and register it. See [Deployment](https://docs.otilm.com/docs/certificate-key/connectors/available-connectors/ejbca-ng-connector/deployment) of the connector.
2. Create your authorities, RA profiles and discoveries again with the new connector.
3. When nothing uses the 1.x connector any more, delete `EJBCA-NG-Connector` under **Connectors**, set `ejbcaNgConnector.enabled: false` and upgrade the platform.

**Keep 1.x for now.** Run it from its own chart, in the namespace of the platform. Its address stays the same, so nothing changes in ILM.

1. Create `ejbca-1x.yaml` from the values of the platform: copy the whole `global` block, and put everything from the `ejbcaNgConnector` block, except `enabled`, at the top level. If they call `ilm-lib.*` helpers, keep those names in this file, because this chart still uses the old library.
2. Set `ejbcaNgConnector.enabled: false` and upgrade the platform. The connector is unavailable until the next step. If a GitOps tool does the upgrade, make sure that it also deletes the old connector's resources.
3. Install the connector:

   ```bash
   helm install ejbca-ng-connector-1x \
     oci://hub.omnitrustregistry.com/ilm-helm/ejbca-ng-connector \
     --namespace <namespace> --version 1.13.1 -f ejbca-1x.yaml
   ```

You can move to 2.x later in the same way.

### Utils Service is removed

ILM no longer needs Utils Service. The previews of uploaded files and the ASN.1 view are now part of Core.

In the user form and in **Finalize issue**, you see the preview of an uploaded certificate only with the permission to create certificates or to import keys. Without it, the upload still works, but there is no preview.

- The upgrade removes the Deployment and the Service of Utils Service, also when `global.utils.enabled` is `true`.
- Remove the key `utilsService` from your values, because the chart refuses it. `global.utils` has no effect, and you can remove it too.
- The `/utils` route of the gateway is gone.
- The platform setting `utilsServiceUrl` is removed, and its stored value is deleted.

If you have clients that call `/utils` directly, they must stop before the upgrade. These functions have no successor: random certificate, certificate identification, extended parse and OID lookup.

For parsing and the ASN.1 structure, use Core instead. Use `POST /api/v1/inspections` for an uploaded file, and `GET /api/v1/certificates/{uuid}/asn1` for a certificate stored in ILM. Core returns the ASN.1 structure as JSON, not as text.

ILM up to 2.21 still uses Utils Service 1.0.2. Its image and chart stay available.

## To 2.21.0

:::warning[Before upgrading]
- Back up your databases. `helm rollback` does not undo the database migrations of this release.
- Do not use `--atomic` (`--rollback-on-failure` in Helm 4). With `--wait`, set `--timeout` to `35m` or more.
- If your saved values set `image.probes.startup.failureThreshold` below 180, remove it: Core needs the time for its database migration. See [Longer Core startup](#longer-core-startup).
- Pass your values with `-f`, not with `--reuse-values`, and remove old image tags from them. See [Third-party images](#third-party-images).
- If a GitOps tool deploys the release, turn its automatic sync off until the upgrade is done.
:::

Plan a maintenance window and follow this order:

1. Convert the queues of the bundled RabbitMQ. See [Quorum queues](#quorum-queues).
2. Stop the Common Credential Provider. See [Common Credential Provider 1.5.0](#common-credential-provider-150).
3. If you use the bundled Keycloak, stop its pods. See [Keycloak 26.8.4](#keycloak-2684).
4. Run `helm upgrade`.
5. If you use them, finish the steps for the [network discovery provider](#network-discovery-provider) and the [OTPKI connector](#otpki-connector). Both also have steps to do before the upgrade.

### Third-party images

The chart moves these images:

| Image     | From            | To              |
|-----------|-----------------|-----------------|
| RabbitMQ  | `4.2.0`         | `4.4.2`         |
| Kong      | `3.9.1`         | `3.9.5`         |
| PgBouncer | `v1.24.1-p1`    | `v1.26.2-p0`    |
| OPA       | `1.10.0-static` | `1.23.3-static` |
| curl      | `8.16.0`        | `8.24.0`        |
| kubectl   | `2.16.1`        | `1.38.0-1`      |

A values file saved from `helm show values` keeps the old image tags. Remove every image tag and digest that you did not set on purpose, for the ILM components too.

The bundled RabbitMQ has to run 4.4.2, because an older broker does not start with the new configuration. If you use your own registry, set `messagingService.image.tag` to `4.4.2` and update `messagingService.image.digest` if you set it. RabbitMQ does not support downgrades: to go back to a backup from before the upgrade, restore the broker volume too.

### Quorum queues

The bundled RabbitMQ now uses [quorum queues](https://www.rabbitmq.com/docs/quorum-queues), which survive the loss of a node in a cluster of three or more. Convert an existing broker before `helm upgrade`, which fails otherwise. The conversion pauses the platform for a few minutes:

1. Stop any client of your own that publishes to the `ilm` exchange. Keep the remote proxies running.
2. Run [`update_messaging_from_2.20.0_to_2.21.0.py`](https://github.com/OmniTrustILM/messaging-rabbitmq/tree/main/deploy/charts/messaging-rabbitmq/scripts/update_messaging_from_2.20.0_to_2.21.0.py) with `kubectl` access to the release namespace. It needs Python 3.8 or later:

   ```bash
   python3 update_messaging_from_2.20.0_to_2.21.0.py --namespace <namespace>
   ```

3. Continue with the upgrade right away. The script leaves the broker ready for the new chart.

If the script stops with an error, fix the cause and run it again in the same directory. It saves the broker's definitions there, with password hashes, so store that file like a credential.

You need more steps if you use another virtual host than `/`, supply the messaging Secret yourself (`global.messaging.existingSecret`), or ran several broker nodes. See [Converting to quorum queues](https://github.com/OmniTrustILM/messaging-rabbitmq/blob/main/deploy/charts/messaging-rabbitmq/README.md#converting-to-quorum-queues) in the RabbitMQ chart.

Check these values:

- `messagingService.replicaCount`, 1 by default, now sets the number of broker nodes. `global.replicaCount` no longer does. For a cluster, set it to 3 or 5.
- `messagingService.persistence.size` is now 1Gi by default, up from 100Mi.
- If the DNS domain of your Kubernetes cluster is not `cluster.local`, set `messagingService.clustering.domain`.

An external RabbitMQ needs no action, because ILM also works with classic queues. To convert its queues, follow [External RabbitMQ: convert to quorum queues](https://github.com/OmniTrustILM/operator/blob/main/docs/site/upgrading.md#external-rabbitmq-convert-to-quorum-queues) in the operator's guide, which applies to Helm installations too.

### Common Credential Provider 1.5.0

The connector is enabled by default. Versions 1.4.x and 1.5.0 must not run side by side, because the older one can read and delete the wrong secrets. Stop it right before `helm upgrade`, which starts the new version:

```bash
kubectl scale deployment common-credential-provider-deployment --replicas=0 --namespace <namespace>
kubectl wait --for=delete pod -l app.kubernetes.io/name=common-credential-provider,pod-template-hash --timeout=120s --namespace <namespace>
```

If you changed `commonCredentialProvider.nameOverride`, use your own name in the selector. If several installations share the database, stop the connector in all of them first.

Check your `commonCredentialProvider` values:

- Do not set the new `encryptionKey.existingSecret` during this upgrade, unless the Secret holds the key the connector already uses. With another key, the stored secrets cannot be read. See [Encryption key](https://github.com/OmniTrustILM/common-credential-provider/blob/main/docs/site/deployment.md#encryption-key).
- `autoscaling` is no longer supported. Remove an autoscaler of your own, because the chart always sets the replica count.

### Keycloak 26.8.4

With `global.keycloak.enabled: true`, the chart upgrades Keycloak from 26.4.2 to 26.8.4. Stop every Keycloak pod before `helm upgrade`, following the [Keycloak upgrade procedure](https://github.com/OmniTrustILM/keycloak-optimized/blob/main/deploy/charts/keycloak-internal/README.md#upgrade). Users cannot sign in until the new version is running.

If a client or service account of your own calls Keycloak's Admin REST API, assign the new client scope `kc-admin-api` to it after the upgrade. Its calls answer 401 without it.

### Network discovery provider

This applies with `networkDiscoveryProvider.enabled: true`. The chart needs provider 1.8.0 or later.

- Before the upgrade, let running discoveries finish.
- After the upgrade, approve the new connector `Network-Discovery-Provider-v2` under **Connectors**. Discoveries can keep using the old `Network-Discovery-Provider`; remove it once nothing uses it. With `registerConnectors: false`, [register the new connector](https://github.com/OmniTrustILM/ip-discovery-provider/blob/main/docs/site/integration-guide.md#registering-the-connector) by hand.
- The provider runs `global.replicaCount` replicas. `networkDiscoveryProvider.replicaCount` no longer takes precedence.
- `networkDiscoveryProvider.autoscaling.enabled: true` now creates a HorizontalPodAutoscaler. Remove your own, and set `networkDiscoveryProvider.image.resources.requests.cpu`, which the default target needs.

### OTPKI connector

With `otpkiConnector.enabled: true`, the chart now deploys OTPKI connector 2.0.0, which works only with OTPKI 2.x.

**With OTPKI 2.x,** reconnect the OTPKI connector in the platform after the upgrade, so that the platform learns what the new version supports.

**With OTPKI 1.0.x,** keep connector 1.1.x. Before the upgrade:

1. Install the `otpki-connector` chart, version 1.1.0, in another namespace. Give it the same `otpki.loginPasswordKey`, or a copy of the Secret named in `otpkiConnector.existingSecret`. With another key, renewal fails for every existing end entity.
2. In the platform, change the connector's URL to `http://otpki-connector-service.<namespace>:8080`.
3. Set `otpkiConnector.enabled: false`. If you also use OTPKI 2.x, leave it enabled and register the new connector by hand under another name.

`otpkiConnector.autoscaling` is no longer supported: the connector runs `global.replicaCount` replicas. Remove an autoscaler of your own.

### EJBCA NG connector

No action is required. The chart keeps the 1.x connector, now 1.13.1; the chart for 2.22.0 [no longer contains it](#ejbca-ng-connector-removed). Version 2.0 has its own chart and does not upgrade 1.x in place; see its [Upgrade notes](https://github.com/OmniTrustILM/ejbca-ng-connector/blob/main/docs/site/deployment.md#upgrade-notes).

### Azure Service Bus

No action is required. The chart now has its own settings for Azure Service Bus and Microsoft Entra ID, so you no longer have to pass them through `additionalEnv`. See [Azure Service Bus](./configurable-parameters.md#azure-service-bus). When you move from a shared access policy to Entra ID, also delete its keys from the messaging Secret, or disable them on the namespace.

### Generated administrator certificate

This applies with `registerAdmin.source=generated`.

- Upgrades now keep the internal admin CA among the trusted certificates. With Helm 4, the upgrade can stop on a conflict; see [Upgrade failed - conflict on trusted-certificates](./troubleshooting.md#upgrade-failed---conflict-on-trusted-certificates).
- If an earlier installation did not create the `admin-secret` Secret, the upgrade does not add it. Build the PKCS#12 file from `tls.crt` and `tls.key` of the `admin-certificate-secret` Secret.

### Core service account

Core's ServiceAccount no longer has access to the Kubernetes API. If containers that you add to Core's pod need it, bind the rights yourself.

## To 2.20.0

:::warning[Before upgrading]
- If you run `helm upgrade` with `--wait` or `--atomic`, set `--timeout` above Core's startup budget, for example `35m`. See [Longer Core startup](#longer-core-startup).
- With an external broker, create the `provider.discovery-work` queue. See [Messaging queue for discovery work](#messaging-queue-for-discovery-work).
- If a CBOM repository URL is set in the platform settings, upgrade cbom-repository to 1.2.0 or later before or together with the platform: Core 2.20.0 pages it with a cursor that 1.1.0 does not serve.
:::

### Longer Core startup

Core migrates the `discovery_certificate` table at startup. On a large installation this takes minutes, and requests that touch discovered certificates wait until it finishes, so plan a maintenance window. To estimate the size:

```sql
SELECT count(*), pg_size_pretty(pg_total_relation_size('core.discovery_certificate'))
FROM core.discovery_certificate;
```

The startup budget (`image.probes.startup.failureThreshold` × `periodSeconds`) is raised to about 30 minutes. If you override either value, keep the product above the migration time. With `--wait` or `--atomic`, a shorter `--timeout` fails the upgrade mid-migration, and `--atomic` then starts the previous Core on a partly migrated database.

### Connector registration on upgrade

`helm upgrade` now registers the enabled connectors and the new interfaces of upgraded ones, as `helm install` does. In 2.20.0 it adds `Software-Cryptography-Provider-v2` next to the existing v1 registration; keep both. If Core or a connector is not ready within 150 seconds, the job skips the registration: register it by hand or run `helm upgrade` again.

- A connector you delete in the platform but keep enabled in your values is registered again, waiting for approval. Disable it in your values to keep it removed.
- Disabling a connector in your values does not remove its registration.

### Messaging queue for discovery work

Core 2.20.0 reads discovery work from a new queue, `provider.discovery-work`. The bundled broker needs no action. With external messaging (`global.messaging.external.enabled: true`), set it up on your broker before the upgrade:

- a durable queue `provider.discovery-work`;
- the messages Core publishes to the `ilm` exchange with the routing key `provider.discovery-work`, routed into it;
- permission for Core's broker user (`global.messaging.coreUsername`) to read from it.

On a topic-based broker such as Azure Service Bus, that is a durable subscription `provider.discovery-work` on the `ilm` topic, filtered on `sys.Label = 'provider.discovery-work'`: Core sends the routing key as the message label. On RabbitMQ, it is a queue on the platform virtual host (`messaging.virtualHost`, `/` by default) bound to the `ilm` exchange, for example with [rabbitmqadmin v2](https://github.com/rabbitmq/rabbitmqadmin-ng):

```bash
rabbitmqadmin --vhost / queues declare --name provider.discovery-work --type classic --durable true
rabbitmqadmin --vhost / exchanges bind --source ilm --destination-type queue \
  --destination provider.discovery-work --routing-key provider.discovery-work
rabbitmqctl set_permissions -p / <core-username> '' '^ilm(-proxy)?$' \
  '^core(\..+|-.+)?$|^provider\.(status-poll|discovery-work)$|^time-quality\.(config-request|results)$'
```

`rabbitmqctl set_permissions` replaces all of the user's permissions on the virtual host; the patterns above are the ones the bundled broker grants Core.

## To 2.19.0

### Additional connector sub-charts

The following sub-charts were added to support additional connectors as optional components:
- OT PKI Connector
- Timestamp Formatting Connector

Both are disabled by default, so no action is required for existing deployments. When you enable a new connector during upgrade, you need to register the connector manually in the platform:
```yaml
otpkiConnector:
  enabled: false
timestampFormattingConnector:
  enabled: false
```

### RabbitMQ virtual host and exchange rename

The default RabbitMQ virtual host has changed from `czertainly` to `/` (the RabbitMQ default), and the exchange names have changed from `czertainly`/`czertainly-proxy` to `ilm`/`ilm-proxy`.

| Parameter                  | Old default        | New default |
|----------------------------|--------------------|-------------|
| `messaging.virtualHost`    | `czertainly`       | `/`         |
| `bootstrap.exchange`       | `czertainly`       | `ilm`       |
| `bootstrap.proxy.exchange` | `czertainly-proxy` | `ilm-proxy` |

:::note[The old names are identifiers, not stale branding]
Left at the defaults above, a pre-2.19.0 deployment created three separate objects in RabbitMQ: the virtual host `czertainly`, the main exchange `czertainly` — a different object that happens to carry the same name — and the proxy exchange `czertainly-proxy`. If your values file set `messaging.virtualHost`, `bootstrap.exchange` or `bootstrap.proxy.exchange`, your deployment created the names you chose instead.

Whichever names yours has, they stay until you migrate. Type them exactly as they exist in the broker wherever you inspect, override, or delete the old topology — that is what RabbitMQ resolves, regardless of the platform having been renamed to ILM.
:::

#### Fresh installation

No manual steps are required. The new virtual host and exchanges are created automatically by `provisioning-rabbitmq` on first startup.

#### Upgrade from a previous version

After `helm upgrade`, `provisioning-rabbitmq` will create the new exchanges and queues on the `/` vhost automatically. The old `czertainly` vhost and its queues remain in RabbitMQ untouched — they are orphaned but not deleted.

**What to do with the old `czertainly` vhost:**

| Situation                                    | Action                                                                                                                                                                                         |
|----------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| No messages in queues / messages can be lost | Delete the `czertainly` vhost from the RabbitMQ management UI after confirming the upgrade is stable.                                                                                          |
| Messages must be preserved                   | Follow the drain procedure below before upgrading.                                                                                                                                             |
| You cannot migrate yet                       | Override `messaging.virtualHost` back to `czertainly` and exchange names back to `czertainly`/`czertainly-proxy` in your values to keep using the old topology until you are ready to migrate. |

##### Drain procedure

Stop new messages from entering the system by scaling down the API gateway:

```bash
kubectl scale deployment api-gateway-deployment --replicas=0 --namespace <your-namespace>
```

Then wait for critical queues to drain using the following script (adjust `RABBIT_HOST`, `AUTH`, and `QUEUES` to match your environment):

```bash
#!/bin/bash
RABBIT_HOST="localhost"
RABBIT_PORT="15672"
AUTH="admin:admin"
VHOST="czertainly"
QUEUES=("core.audit-logs")

echo "Waiting for queues to drain on vhost '$VHOST'..."

while true; do
  TOTAL=0
  for QUEUE in "${QUEUES[@]}"; do
    ANSWER=$(curl -sS --fail -u "$AUTH" \
      "http://$RABBIT_HOST:$RABBIT_PORT/api/queues/$(printf '%s' "$VHOST" | sed 's|/|%2F|g')/$QUEUE") || ANSWER=""
    COUNT=$(printf '%s' "$ANSWER" | grep -o '"messages":[0-9][0-9]*' | head -1 | cut -d: -f2)
    if [ -z "$COUNT" ]; then
      echo "Cannot read the number of messages in $QUEUE. Do not upgrade yet." >&2
      exit 1
    fi
    echo "  $QUEUE: $COUNT messages"
    TOTAL=$((TOTAL + COUNT))
  done

  echo "Total remaining: $TOTAL"

  if [ "$TOTAL" -eq 0 ]; then
    echo "All queues drained. Safe to upgrade."
    exit 0
  fi

  sleep 5
done
```

Once the script prints `Safe to upgrade`, run `helm upgrade` as usual. If it stops with an error, correct the settings at its top and run it again. The API gateway will be restored automatically as part of the upgrade.


## To 2.18.0

This release rebrands the Helm charts from CZERTAINLY to ILM (OmniTrust ILM). The umbrella chart was renamed from `czertainly` to `ilm`, and the library chart from `czertainly-lib` to `ilm-lib`. Container images, registry, database defaults, Keycloak realm, and project URLs were all updated.

### Manual steps required when upgrading from any earlier version

The rebrand changes the rendered values of `app.kubernetes.io/name` (the Deployment selector), `ilm.fullname` (the optional Ingress resource name), and the Keycloak realm/client identifiers. Three constraints make `helm upgrade` fail without manual intervention:

1. **`Deployment.spec.selector` is immutable** — the existing `core-deployment` selector cannot be patched in place.
2. **The nginx Ingress admission webhook rejects duplicate host/path** — the new Ingress would briefly coexist with the old (renamed) one, both claiming the same host and path.
3. **Keycloak `--import-realm` fails with a duplicate primary-key error** — the realm in the database has the same UUID as in the new realm JSON but a different name (`CZERTAINLY` vs `ILM`).

:::warning[Order matters]
Perform the steps below in the order shown. In particular, run the Keycloak migration script BEFORE running `helm upgrade` — the script needs the still-running pre-upgrade Keycloak to be reachable. If you run `helm upgrade` first, the new Keycloak pod will crash on startup and the script will be unable to connect.
:::

#### 1. Migrate the Keycloak realm

| Deployment                    | Configuration                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
|-------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Fresh installation            | The new ILM realm is automatically created. No manual changes are required.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| Upgrade from previous version | The existing `CZERTAINLY` realm must be renamed and its clients, default role, audience mapper, and built-in client URLs updated to match the new `ILM` identifiers in the realm JSON shipped with this release. Use the provided Python script [update_realm_from_2.17.0_to_2.18.0.py](https://github.com/OmniTrustILM/keycloak-optimized/tree/main/deploy/charts/keycloak-internal/scripts/update_realm_from_2.17.0_to_2.18.0.py). The script will prompt you for the Keycloak URL, admin username, and password. It is idempotent (safe to run multiple times) and serves as documentation for the necessary changes — every UUID is preserved, only human-readable identifiers and URLs are updated, so existing users, sessions, group memberships, and client secrets are not affected. |

The script connects via the Keycloak Admin REST API, so it works against any Keycloak (chart-managed or external) and does not depend on any specific database access.

:::info[Upgrading from a chart version older than 2.17.0]
If you are upgrading from a chart version older than 2.17.0, also run the realm-update scripts for each version transition you are crossing, in version order, BEFORE running the rebrand script. Those older scripts target the `CZERTAINLY` realm by name, which only exists until the rebrand-rename completes. The natural order is:

1. [`update_realm_from_2.7.0_to_2.14.0.py`](https://github.com/OmniTrustILM/keycloak-optimized/tree/main/deploy/charts/keycloak-internal/scripts/update_realm_from_2.7.0_to_2.14.0.py) — only if upgrading from a chart version earlier than 2.14.0
2. [`update_realm_from_2.14.0_to_2.17.0.py`](https://github.com/OmniTrustILM/keycloak-optimized/tree/main/deploy/charts/keycloak-internal/scripts/update_realm_from_2.14.0_to_2.17.0.py) — only if upgrading from a chart version earlier than 2.17.0
3. [`update_realm_from_2.17.0_to_2.18.0.py`](https://github.com/OmniTrustILM/keycloak-optimized/tree/main/deploy/charts/keycloak-internal/scripts/update_realm_from_2.17.0_to_2.18.0.py) — always, this is the rebrand-rename script
:::

#### 2. Delete the old core and pg-bouncer deployment

```bash
kubectl delete deployment core-deployment --namespace <your-ilm-namespace>
kubectl delete deployment pg-bouncer-deployment --namespace <your-ilm-namespace>
```

This removes only the Deployment objects; existing data is unaffected (ILM is stateless at this layer). There will be brief downtime while the new core and pg-bouncer pods become ready after the upgrade.

#### 3. Delete the old ingress (only if `ingress.enabled: true`)

List the existing Ingresses to find the one bound to your ILM hostname (the exact name depends on your release name, because the fullname helper drops the chart-name suffix when the release name already contains the chart name):

```bash
kubectl get ingress --namespace <your-ilm-namespace>
kubectl delete ingress <existing-ingress-name> --namespace <your-ilm-namespace>
```

#### 4. Run helm upgrade

After the three cleanups above, run `helm upgrade` as usual. Helm will create the new resources, and the new Keycloak pod will boot cleanly because the realm in the database now matches the new identifiers.

If you apply the rendered manifest out of band (e.g., `helm template ... | kubectl apply -f -`, or via a GitOps tool) instead of running `helm upgrade`, the same three cleanups (steps 1–3) are required before re-applying — the constraints are at the Kubernetes API server / Ingress controller / Keycloak layer, not in Helm.

### Stable identifier going forward

The umbrella chart now ships with `nameOverride: platform-core` in its default values, decoupling selectors and fullname-based resources from the chart name. Sub-charts have analogous `nameOverride` defaults set to their respective chart names. Future chart renames will not require similar manual cleanup.

:::warning[Do not override nameOverride]
Passing `--set nameOverride=...` (or setting `nameOverride` in your custom values) at install or upgrade time will reintroduce the same risk on subsequent upgrades. Leave the default values intact.
:::

## To 2.15.0

### New connector sub-charts

The following sub-charts were added to support additional connectors as optional components:
- Webhook Notification Provider

When you enable new connector during upgrade, you need to register the connector manually in the platform:
```yaml
webhookNotificationProvider:
  enabled: false
```

### User option removed from PgBouncer

The `user` configuration option was removed from the `pg-bouncer` sub-chart to avoid conflicts with the running user in the container for different K8s distributions. If you need to set the user, you can do it by setting the following properties in the `pgBouncer` section of the `values.yaml` file:
```yaml
pgBouncer:
  section:
    pgbouncer:
      user: "postgres"
```

### Removed default runAsUser option

The default `runAsUser` was removed from the Helm chart for optimized deployment on different K8s distributions, including OpenShift. The `runAsUser` value can be set in the `securityContext` and `podSecurityContext` sections of the `values.yaml` file.

### Global configuration of replica count

The global `replicaCount` parameter was introduced to allow setting the number of replicas for all components in the platform. The parameter can be set in the `global` section of the `values.yaml` file:
```yaml
global:
  replicaCount: 1
```

## To 2.14.1

### External messaging support

The platform now supports external messaging services. The messaging service can be configured to use external RabbitMQ. The internal RabbitMQ service is still supported and considered as default option.

In order to use external messaging service, the following parameters must be set in the values:
```yaml
global:
  messaging:
    external:
      # Enable external messaging service
      enabled: true
      # Hostname of the external messaging service
      host: "my.messaging.com"
      amqp:
        # AMQP port of the external messaging service
        port: 5672
    # Username for the external messaging service
    username: "messaging-user"
    # Password for the external messaging service
    password: "your-strong-password"

# Disable internal messaging service, as external messaging service is going to be used
# If it is not disabled, the internal messaging service will be deployed, but not used
messagingService:
  enabled: false
```

## Database connection pooling using PgBouncer

The platform now supports database connection pooling using PgBouncer. The PgBouncer service is enabled by default and can be configured using the following parameters:
```yaml
global:
  database:
    pgBouncer:
      enabled: true
      host: "pg-bouncer-service"
      port: 5432
```

## To 2.14.0

:::warning[Breaking changes]
This version introduced breaking changes in the configuration of OAuth2 providers and logging that need your attention.
:::

### OAuth2 provider configuration

The platform now supports multiple configurations of OAuth2 providers. If you are using the internal Keycloak for authentication (`global.keycloak.enabled=true`), a different approach must be applied depending on whether you are deploying the platform for the first time or upgrading from a previous version:

| Deployment                    | Configuration                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
|-------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Fresh installation            | The OAuth2 `internal` provider is automatically configured. No manual changes are required.                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| Upgrade from previous version | The OAuth2 `internal` provider is automatically configured. However, changes to the OAuth2 Keycloak client configuration must be applied manually. For a convenient upgrade, use the provided Python script [update_realm_from_2.7.0_to_2.14.0.py](https://github.com/OmniTrustILM/keycloak-optimized/tree/main/deploy/charts/keycloak-internal/scripts/update_realm_from_2.7.0_to_2.14.0.py). The script will prompt you for the required parameters and update the Keycloak client configuration. It also serves as a guide and documentation for the necessary changes. |

### Logging configuration

The logging was updated to support structured records and better integration with the logging infrastructure. The previous implementation of audit logs was removed and replaced with the new implementation.

:::danger[Audit logs]
It is recommended to create a backup or export of all audit logs you want to keep before upgrading to this version. The audit logs are reset during the upgrade.
:::

The `logging.audit.enabled` parameter was removed. The audit logs are now configured in the platform.
For more information on logging and how to configure it, see the [Logging](https://docs.otilm.com/docs/certificate-key/logging/overview) section in the documentation.

### Changed parameters

The following parameters were changed or removed. Please update your configuration accordingly:

- Configuration of header names and OIDC for API gateway is removed in favor of the new OAuth2 provider configuration. Particularly, the `auth`, `oidc`, and `hostAliases` parameters were removed from the `apiGateway` section and are not supported anymore.
- The certification authentication header name was changed from default `X-APP-CERTIFICATE` to `ssl-client-cert` in the `auth.header.certificate` parameter. Be sure to update your configuration if you are using the certificate-based authentication and terminate the SSL connection outside the platform.

## To 2.13.1

Added support for custom command and args for the containers. The following parameters were added to the umbrella chart and all sub-charts:
```yaml
# custom command and args
command: []
args: []
```

### Removed deprecated sub-charts

Deprecated sub-charts were removed:
- MS ADCS Connector
- API Gateway HAProxy

You can remove the deprecated dependencies from the umbrella chart, if they are still used (they will not be applied anymore):
```yaml
msAdcsConnector:
  nameOverride: ms-adcs-connector
  enabled: false
```

## To 2.13.0

### Additional connector sub-charts

The following sub-charts were added to support additional connectors as optional components:
- CT Logs Discovery Provider

When you enable new connector during upgrade, you need to register the connector manually in the platform:
```yaml
ctLogsDiscoveryProvider:
  enabled: false
```

## To 2.11.0-1

### Additional connector sub-charts

The following sub-charts were added to support additional connectors as optional components:
- HashiCorp Vault Connector

When you enable new connector during upgrade, you need to register the connector manually in the platform:
```yaml
hashicorpVaultConnector:
  enabled: false
```

See the [ILM Helm chart 2.11.0-1 release notes](https://github.com/OmniTrustILM/helm-charts/releases/tag/2.11.0-1) for more information.

## To 2.11.0

### New PyADCS connector

To resolve compatibility issues and improve performance of the ADCS certificate related operations and authentication, the new ADCS connector was introduced based on Python technology.
MS ADCS connector is considered from this version as deprecated and will be removed in the future.

When you enable PyADCS connector during upgrade, you need to register the connector manually in the platform:
```yaml
pyAdcsConnector:
  enabled: true
```

See the [ILM Helm chart 2.11.0 release notes](https://github.com/OmniTrustILM/helm-charts/releases/tag/2.11.0) for more information.

## To 2.9.0

### Persistent volume provisioner

This version introduced requirement for the persistent volume provisioner support in the underlying infrastructure. The `StorageClass` is required to be available in the cluster. The volumes are dynamically provisioned by default, but it can be changed by setting existing persistent volume claim or disabling persistence (which will use `emptyDir` volume).

The list of components that need persistence can be found in the [Overview - Persistence](./overview.md#persistence) section.

:::warning[Persistent volume claim]
The provisioner of the persistent volume must be properly configured to upgrade the platform, in case the dynamic storage should be created. In case the dynamic provisioning is not enabled, the persistent volume claim must be created manually before upgrading the platform. Form more information see [Dynamic Volume Provisioning](https://kubernetes.io/docs/concepts/storage/dynamic-provisioning/).
:::

### Container image configuration and repository

To support multiple container registries, including better support for privately managed registries, where there are different naming conventions and images are organized in projects, we have split image `repository` property to `repository` and `name`.

This allows to control the repository name using the global configuration, providing better support for private repositories with different organization of images and repositories. For example the following values:

```yaml
global:
  image:
    registry: myregistry.com
    repository: ilm/project

image:
  # default registry name
  registry: hub.omnitrustregistry.com
  repository: ilm
  name: core
  tag: 2.9.0
```

will result in the following image name: `myregistry.com/ilm/project/core:2.9.0`.

### Customization of the deployment

The deployment of the platform can be customized using the following parameters:
```yaml
initContainers: []
sidecarContainers: []
additionalVolumes: []
additionalVolumeMounts: []
additionalPorts: []
additionalEnv:
  variables: []
  configMaps: []
  secrets: []
```

When the parameters are set globally, they are applied to all charts and sub-charts. When the parameters are set for specific chart or sub-chart, they are applied only to the sub-chart. If they global and local parameters are defined, they are merged together.

## To 2.8.0

Using `NodePort` to access the platform should be configured on API Gateway level, not for the Core service (as a service in `ilm` chart). The `nodePort` parameter is included for both `admin` and `consumer` service in `api-gateway-kong` sub-chart. The proper way to configure `NodePort` is:

```yaml
ingress:
  # disable ingress as we are going to use direct access to the platform
  enabled: false

apiGateway:
  service:
    # use NodePort to access the platform
    type: "NodePort"
    consumer:
      port: 8000
      nodePort: 30080
    admin:
      port: 8001
      nodePort: 30081
```

See the [ILM Helm chart 2.8.0 release notes](https://github.com/OmniTrustILM/helm-charts/releases/tag/2.8.0) for more information.

## To 2.7.1

### Enabling Utils Service

Enabling parameter of Utils Service was moved from the `utilsService.enabled` to global parameters:
```yaml
global:
  utils:
    enabled: false
```

See the [ILM Helm chart 2.7.1 release notes](https://github.com/OmniTrustILM/helm-charts/releases/tag/2.7.1) for more information.

## To 2.7.0

### Cleanup of the global parameters

The global parameters were cleaned up and reorganized.

The following default parameters were removed. They must be explicitly set now in the values, if you want to use them. Check your current configuration and update it accordingly:
```yaml
global:
  database:
    type: ""
    host: ""
    port: ""
    name: ""
    username: ""
    password: ""
  trusted:
    certificates: ""
```

Hostname was introduced as a global parameter that can be shared across the deployment. The main reason is optional implementation of the internal Keycloak service that requires to know the hostname of the platform to properly set URLs:
```yaml
global:
  hostName: ""
```

Administrator registration information is introduced as global parameters. This allows to share for example the same data with internal Keycloak, if enabled. If you want to keep the client certificate-based authentication for administrator, configure certificate in the `registerAdmin.admin.certificate` parameter:
```yaml
global:
  admin:
    username: ""
    password: ""
    name: ""
    surname: ""
    email: ""
```

Be aware that you can always enable auto-provisioning of the users with JSON ID using the following parameter:
```yaml
authService:
  createUnknownUsers: "true"
  createUnknownRoles: "true"
```

### Hardening of the deployment

The deployment was hardened to be more secure and stable. The following changes were made for every container:
- running as non-root user
- running with read-only root filesystem
- specified default `securityContext`
- added configuration and default values for `livenessProbe`, `readinessProbe` and `startupProbe`
- added configuration for resource limits and requests

### Optional services

New optional services were added to the umbrella chart:
- Keycloak internal service
- Utils service

Keycloak internal service is disabled by default and can be enabled by setting the following values:
```yaml
global:
  keycloak:
    enabled: true
    # client secret must be set if keycloak is enabled
    clientSecret: ""
```

Utils service is disabled by default and can be enabled by setting the following values:

```yaml
utilsService:
  enabled: false
```

See the [ILM Helm chart 2.7.0 release notes](https://github.com/OmniTrustILM/helm-charts/releases/tag/2.7.0) for more information.

## To 2.6.0

### ACME endpoint and trusted IPs

The API gateway sub-chart was updated to support ACME endpoint and trusted IPs.
Trusted IP addresses defines blocks that are known to send correct `X-Forwarded-*` headers which is important to generate correct URLs for the clients communicating with the platform behind gateway and proxy.

Trusted IP addresses can be configured in the API gateway dependency for the umbrella:
```yaml
apiGateway:
  trustedIps: ""
```

### Additional connector sub-charts

The Software Cryptography Provider connector was added as sub-chart to the umbrella chart.

When you enable new connector during upgrade, you need to register the connector manually in the platform:
```yaml
softwareCryptographyProvider:
  enabled: false
```

See the [ILM Helm chart 2.6.0 release notes](https://github.com/OmniTrustILM/helm-charts/releases/tag/2.6.0) for more information.

## To 2.5.2

### Container image configuration

Configuration of container registry has changed. The new configuration is more flexible and allows to use multiple container registries, including configuration of registry globally.

Every image that is supported in the umbrella chart or sub-charts now has the following structure:
```yaml
image:
  # default registry name
  registry: hub.omnitrustregistry.com
  # default repository name
  repository: ilm/core
  # default image tag
  tag: "2.5.2"
  # the digest to be used instead of the tag, will override tag if specified
  digest: ""
  # default image pull policy
  pullPolicy: IfNotPresent
  # array of image pull secrets
  pullSecrets: []
```

Container registry and image pull secrets can be also configured globally for the umbrella chart and all of its sub-charts using global parameters, for example:
```yaml
global:
  image:
    # registry name
    registry: "harbor.ilm.online"
    # array of secret names
    pullSecrets:
      - harbor-registry-credentials
      - dockerhub-registry-credentials
```

### Additional connector sub-charts

The following sub-charts were added to support additional connectors as optional components:
- Cryptosense Discovery Provider
- Network Discovery Provider
- Keystore Entity Provider

When you enable new connector during upgrade, you need to register the connector manually in the platform:
```yaml
cryptosenseDiscoveryProvider:
  enabled: false

networkDiscoveryProvider:
  enabled: false

keystoreEntityProvider:
  enabled: false
```

See the [ILM Helm chart 2.5.2 release notes](https://github.com/OmniTrustILM/helm-charts/releases/tag/2.5.2) for more information.
