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

Before selecting an `existingSecret` option, create the complete credential bundle in the release namespace under a new name that differs from the chart-managed Secret. For example, Core's `database.existingSecret` must not be `core-secret`, and the shared `global.messaging.existingSecret` must not be `messaging-secret`. The same rule applies to each component's generated Secret name and to standalone messaging bundles.

Then update the corresponding references and upgrade using the selected fixed chart version. Selecting an external reference removes the generated credential Secret from the chart. Helm can delete that previously managed resource during upgrade, so pointing the reference back to its old name would leave the workload without credentials. Charts reject these name collisions; an existing Secret is not a request to retain the previous chart-managed resource.

## MCP on an existing installation

Keycloak imports the realm, and MCP's objects with it, only when it creates the realm. On an existing installation, add the objects with [`mcp_realm.py`](https://github.com/OmniTrustILM/helm-charts/tree/main/charts/keycloak-internal/scripts/mcp_realm.py) `enable` before switching MCP on in `managed` mode, and run `enable` again with the new settings when `global.mcp.delegation.group`, `global.mcp.cimd.enabled` or MCP's client secret changes later. After turning MCP off or switching it to `external` mode, remove the objects with `mcp_realm.py cleanup`. With `keycloakInternal.realmImport.existingSecret` the realm you supply must contain the objects itself.

The script needs Python 3.10 or later with `requests`. It asks for the Keycloak URL, an administrator of the `master` realm and, for `enable`, ILM's public host and MCP's client secret. Its options:

- `--group NAME` (`enable`): let `ilm-mcp` act only for the members of this group, as `global.mcp.delegation.group` does; the group is created when missing.
- `--no-cimd` (`enable`): leave out the client policy `mcp-cimd`, and remove it, as `global.mcp.cimd.enabled: false` does.
- `--dry-run`: print the planned changes and write nothing.
- `--insecure`: disable TLS certificate validation.

`enable` changes nothing and stops with an error when it finds a secret rotation in progress on `ilm-mcp`, which updating the client would clear, or an MCP client scope assigned with the wrong type. Finish or remove the rotation, or change the scope's assigned type in the admin console, then run `enable` again.

Core restarts by itself when managed MCP is switched on or off, and registers the bundled provider again, with or without `ilm-mcp` as its allowed delegate. That registration replaces the whole configuration of the `internal` provider at every Core start, so delegates or other settings added to it by hand are lost. An installation that manages the provider itself sets `registerInternalKeycloak: false`, and Core then never registers it: add `ilm-mcp` to the provider's `allowedDelegates` yourself, with `delegateClaim` set to `client_id`, and remove it again, keeping any other delegates, when MCP is turned off or switched to `external` mode.

:::warning[Keycloak without the cimd feature]
A realm that holds the `mcp-cimd` client profile or policy fails every sign-in with HTTP 500 while Keycloak lacks the `cimd` feature, ILM's own sign-in included. Before moving the bundled Keycloak to an image without `cimd`, run `mcp_realm.py cleanup`, or set `global.mcp.cimd.enabled: false` and run `mcp_realm.py enable --no-cimd`.
:::

Kong's MCP route removes the client certificate header named in `auth.header.certificate`. Kong applies a changed name only at its next restart. Set the name as `global.auth.header.certificate`, which the gateway sees, and Kong restarts by itself. A name set only as `auth.header.certificate` is not visible to its pod: restart `api-gateway-deployment` after changing it.

## To 2.21.0

:::warning[Before upgrading]
- Back up the PostgreSQL database and plan a maintenance window: Core's database migration blocks writes while it runs and cannot be undone. If you run `helm upgrade` with `--wait`, set `--timeout` above Core's startup budget, for example `35m`. See [Core database migration](#core-database-migration).
- With the bundled RabbitMQ, convert the existing queues to quorum queues before `helm upgrade`. It pauses the platform for a few minutes. See [Quorum queues](#quorum-queues).
- With the Common Credential Provider enabled, the default, stop it right before `helm upgrade`. See [Common Credential Provider 1.5.0](#common-credential-provider-150).
- With the bundled Keycloak (`global.keycloak.enabled: true`), plan authentication downtime and stop every Keycloak pod right before `helm upgrade`. See [Keycloak 26.8.4](#keycloak-2684).
- With `networkDiscoveryProvider.enabled: true`, let running discoveries finish first. See [Network discovery provider registration](#network-discovery-provider-registration).
- Remove the image tags of the previous version from your saved values. See [Third-party images](#third-party-images).
- With `otpkiConnector.enabled: true` and an OTPKI 1.0.x installation, move its `Connector` to connector 1.1.x outside this chart first. See [OTPKI connector](#otpki-connector).
:::

### Core database migration

Core migrates its database when it starts. The migration builds indexes and rewrites rows in tables that can be large, such as `certificate`, `certificate_request` and `discovery_certificate`, and requests that write to a table wait while it is migrated. On a large installation this takes minutes, so plan a maintenance window. To see how large the affected tables are:

```sql
SELECT c.relname AS table_name, c.reltuples::bigint AS estimated_rows,
       pg_size_pretty(pg_total_relation_size(c.oid)) AS size
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'core'
  AND c.relname IN ('certificate', 'certificate_request', 'cryptographic_key', 'cryptographic_key_item',
                    'discovery_certificate', 'group_association', 'owner_association', 'trigger_history')
ORDER BY pg_total_relation_size(c.oid) DESC;
```

The migration cannot be undone, and neither `helm rollback` nor an earlier Core image reverses it. Back up the database right before the upgrade and check that the backup restores. To return to 2.20.x, restore that backup first.

Core has about 30 minutes to start, as in 2.20.0 (`image.probes.startup.failureThreshold` × `periodSeconds`). If your database may need longer, or you override either value, keep the product above the migration time: a pod that is restarted during a migration step starts that step over. With `--wait`, a `--timeout` shorter than the migration reports the upgrade as failed while Core is still migrating. Do not use `--atomic` (`--rollback-on-failure` in Helm 4) for this upgrade: it would start the previous Core on a migrated database.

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

:::warning[Saved values keep the old images]
A values file saved from `helm show values` contains the image tags of the version it was saved from, and `helm upgrade` keeps using them. Before upgrading, remove `image.tag`, `opa.image.tag`, `curl.image.tag`, `kubectl.image.tag` and `timeQualityMonitor.image.tag` from the file, and any other image tag or digest that you did not set on purpose, so that the defaults of the new chart apply.
:::

The bundled RabbitMQ has to run 4.4.2, because the chart's broker configuration has a setting that RabbitMQ 4.2 does not know, and a 4.2 broker does not start with it. If your values set `messagingService.image.tag` or `messagingService.image.digest`, remove both. If you have to keep them, for example for your own registry, set the tag to `4.4.2` and the digest to the digest of that image: when a digest is set, it is used instead of the tag.

RabbitMQ does not support downgrades. When restoring the platform from a pre-upgrade backup, restore the broker volume from that backup too.

### Quorum queues

ILM's twelve queues are now [quorum queues](https://www.rabbitmq.com/docs/quorum-queues), and quorum is the default queue type of the platform virtual host, so the queues that provisioning creates for proxies and Core instances are quorum queues too. A quorum queue keeps its messages on several broker nodes: with three or more broker nodes (`messagingService.replicaCount`), each queue grows to three members as the nodes join, and then survives losing one node. Before maintenance on a broker node, check that it can be stopped with `rabbitmq-queues check_if_node_is_quorum_critical`. Quorum queues also work on a single node. ILM's twelve queues have no delivery limit, so, as with classic queues, a message that keeps failing is delivered again rather than dropped. The queues that provisioning creates for proxies and Core instances have RabbitMQ's default limit of 20 deliveries.

The broker volume (`persistence.size`) now defaults to 1Gi, which leaves room for message backlogs and RabbitMQ's free disk limit. The broker rolls its quorum write-ahead log over at 32 MiB, so that a volume that keeps 100Mi still works while its queues are drained.

The bundled broker now forms a cluster when it runs more than one node; before 2.21.0, additional nodes started but never joined the first one. Its node count is `messagingService.replicaCount` (default 1) and no longer follows `global.replicaCount`, so Core can run more replicas than the broker has nodes. A broker that ran several nodes only through `global.replicaCount` runs one node after the upgrade unless `messagingService.replicaCount` is set; since those nodes never clustered, set it to 3 or 5 when you want a clustered broker. Run one, three or five nodes: with two, the queues stop when either node does. A node counts as ready once it accepts AMQP connections, and a stopping node waits, for up to its grace period `messagingService.terminationGracePeriodSeconds` (default 600) less a minute for its shutdown, until every quorum queue keeps its majority without it, so a rolling update restarts one node at a time. The nodes find each other through the DNS domain of the Kubernetes cluster; if it is not `cluster.local`, set `messagingService.clustering.domain`. Reducing the number of nodes later needs manual steps for each node that leaves; see [Clustering](https://www.rabbitmq.com/docs/clustering) in the RabbitMQ documentation.

A fresh installation needs no action.

#### Bundled RabbitMQ

An existing broker keeps its classic queues after `helm upgrade`: RabbitMQ skips queues that already exist when it loads the new definitions, and cannot change a queue's type in place. The broker's StatefulSet now starts its nodes in parallel, so that they can form the cluster again after a full restart, and has a 1Gi volume template. A StatefulSet cannot change either, so `helm upgrade` fails on the old one. Prepare the broker before upgrading:

1. Back up the platform as before every upgrade.
2. Run [`update_messaging_from_2.20.0_to_2.21.0.py`](https://github.com/OmniTrustILM/helm-charts/tree/main/charts/messaging-rabbitmq/scripts/update_messaging_from_2.20.0_to_2.21.0.py) with `kubectl` access to the release namespace. It needs Python 3.8 or later and nothing else, and also works for an installation of 2.19.0.

   ```bash
   python3 update_messaging_from_2.20.0_to_2.21.0.py --namespace <namespace>
   ```

3. Run `helm upgrade` right away.

If Argo CD or another tool syncs the release, turn its automatic sync off before running the script, so that it does not start the stopped components or bring back the old StatefulSet, and turn it on again with the new chart version afterwards.

The script stops the API gateway and the scheduler, waits until Core has emptied ILM's queues and the remote proxies their own queues, refuses what the enrolled proxies publish, stops provisioning and Core, and waits until no other client that may publish to the `ilm` exchange is connected. The proxies stay connected and keep reading their own queues; their health checks and any other message they send fail until ILM runs again, so no proxy needs to be stopped. Stop any other client that publishes to the `ilm` exchange with the broker credentials, or the script stops and names its broker user. It then creates ILM's queues, Core's per-pod queues and the enrolled proxies' queues again as quorum queues, restores their bindings, among them the ones that connect enrolled proxies, and starts the components again. A proxy's queue empties only while the proxy is connected; the script names any queue that does not empty, and changes nothing. While it works, anything the broker cannot route, such as a reply from a remote proxy, waits in a queue `ilm-conversion.<exchange>` instead of being dropped; the broker then returns those messages to their queues, which can take a few minutes, and the script deletes the hold queue, or keeps it with any message that nothing routes. The latest-only queues `time-quality.config` and `time-quality.config-request` lose their one message, which Core publishes again when it starts. The time-quality monitor runs in the Core pod and stops with it. Finally, it grows the broker volumes to 1Gi where their StorageClass allows volume expansion, and deletes the broker's StatefulSet without its pods, so that `helm upgrade` can create it with the new start order and template. The broker keeps its node name and data.

The script saves the broker's definitions to a local file first; the file contains the broker users' password hashes, so store it like a credential. If a queue does not empty within ten minutes (`--drain-timeout`), or a message reaches any of the queues being converted after the last check, the script starts the components again and changes nothing; run it again. If a later step fails or the script is interrupted, the components stay stopped: fix the cause and run the script again in the same directory to finish. Pass `--vhost` when the platform's virtual host (`global.messaging.virtualHost`) is not `/`, `--exchange` and `--proxy-exchange` when the broker's exchanges are not `ilm` and `ilm-proxy`, for example on a deployment that kept the pre-2.19.0 names `czertainly` and `czertainly-proxy` (the proxy exchange is `provisioningRabbitMq.bootstrap.proxy.exchange`), and `--ilm-namespace` when the broker runs in another namespace than ILM.

A broker without persistence (`persistence.enabled: false`) loses the queues and bindings that provisioning created, for proxies among them, whenever it restarts, and so also during this upgrade.

With `global.messaging.existingSecret`, the broker loads its definitions from your Secret, which this chart version does not change. After the conversion, convert the `messaging.definitions.json` your Secret holds, so that a rebuilt broker creates quorum queues too:

```bash
(umask 077
 kubectl get secret <your-secret> --namespace <namespace> -o jsonpath='{.data.messaging\.definitions\.json}' \
  | base64 -d \
  | jq '.vhosts |= map(.metadata.default_queue_type = "quorum")
        | .queues |= map(.arguments += {"x-queue-type": "quorum", "x-delivery-limit": -1})' \
  > definitions.json)
```

Store `definitions.json` as the `messaging.definitions.json` key of your Secret with the tool that manages it, then delete the file: it contains the broker users' passwords.

##### Separate broker nodes

Before 2.21.0, broker nodes beyond the first did not join it. Under RabbitMQ 4 they never finished starting, but a node that did start ran as a broker of its own, and clients may have used it. The script then stops before changing anything and names those pods. For each of them, check its queues:

```bash
kubectl exec <pod> --namespace <namespace> -c rabbitmq -- rabbitmqctl list_queues -p <vhost> name messages
```

When a queue there holds messages, let Core consume them or move them to the same queue on `messaging-statefulset-0`, for example with the [Shovel](https://www.rabbitmq.com/docs/shovel) plugin. When the queues of all those pods are empty, scale the broker down to its first node, so that the old StatefulSet does not start the others again, and delete the volumes of every node beyond the first:

```bash
kubectl scale statefulset messaging-statefulset --replicas=1 --namespace <namespace>
kubectl delete pvc data-messaging-statefulset-<n> --namespace <namespace>
```

Then run the script again. Before `helm upgrade`, set `messagingService.replicaCount` to the number of nodes you want (3 or 5); `helm upgrade` starts the other nodes again with empty volumes, and they join the cluster.

#### External RabbitMQ

No action is required: ILM works with classic queues. To let ILM's queues survive the loss of a node on a clustered broker, convert them in a maintenance window, following the steps for an external broker in the [ILM operator's upgrade guide](https://github.com/OmniTrustILM/operator/blob/main/docs/site/upgrading.md#external-rabbitmq-convert-to-quorum-queues), which apply to a Helm installation as well; that section arrives with 2.21.0. Pause the API gateway, the scheduler, provisioning and Core with `kubectl scale`, and scale them back to their previous replica counts afterwards; the time-quality monitor runs in the Core pod and stops with Core.

#### Azure Service Bus

No action is required. Queue types exist only in RabbitMQ.

### Azure Service Bus with Entra ID

Two values now describe an external Azure Service Bus: `global.messaging.external.brokerType: servicebus`, which sets `BROKER_TYPE` and `BROKER_URL` on Core and the scheduler, and `global.messaging.external.authentication: entraId`, with which the chart no longer requires the messaging usernames and passwords of Core, the scheduler and the time-quality monitor. See [Azure Service Bus](./configurable-parameters.md#azure-service-bus).

No action is required: an installation that sets neither value renders as before, including one that passes `BROKER_TYPE` and `BROKER_URL` through `additionalEnv`. After you set `brokerType: servicebus`, those two entries can go, unless your `BROKER_URL` carries options of your own; an entry you keep in `additionalEnv.variables` takes precedence over the chart's, while one in `additionalEnv.secrets` or `additionalEnv.configMaps` does not. To move from a shared access policy to Entra ID, set both values, add the Entra ID settings to Core's `additionalEnv` and to `schedulerService.additionalEnv`, and, with the time-quality monitor enabled, to `timeQualityMonitor.additionalEnv` (see [The time-quality monitor sidecar](./configurable-parameters.md#the-time-quality-monitor-sidecar)), then remove the messaging usernames and passwords from your values. Keys the chart wrote earlier can stay in its messaging Secret, so delete them there, or disable shared access keys on the namespace. Workload and managed identity for the monitor need 1.0.3, the chart's new default image; if your values pin `timeQualityMonitor.image.tag` or `timeQualityMonitor.image.digest` to an earlier image, move the pin in the same upgrade.

### Connector response size

Core accepts connector responses of up to 16 MB. In 2.20.x, responses of up to 20 MB could pass. If one of your connectors returns more than 16 MB, raise the limit in Core's environment:

```yaml
additionalEnv:
  variables:
    - name: CONNECTOR_API_CLIENT_MAX_IN_MEMORY_SIZE
      value: 20MB
```

### Network discovery provider replicas

The network discovery provider follows `global.replicaCount` again, as the other connectors do, and `networkDiscoveryProvider.replicaCount` no longer takes precedence over it. In 2.20.0 it could be held to one replica because a Discovery v2 run lived in the memory of the pod that started it; Core now keeps each run's position, so any replica serves any call. If you set `networkDiscoveryProvider.replicaCount: 1` with a higher `global.replicaCount`, the provider runs as many replicas as the rest of the platform after the upgrade, and each of them needs memory for the Discovery v2 slices it serves; see `image.resources` in the [chart's parameters](https://github.com/OmniTrustILM/ip-discovery-provider/blob/main/deploy/charts/network-discovery-provider/README.md#configurable-parameters).

Those replicas must run provider 1.8.0 or later. If your values pin `networkDiscoveryProvider.image.tag` or `networkDiscoveryProvider.image.digest` from an earlier release, move it in the same upgrade: an earlier provider keeps each Discovery v2 run in the memory of one pod, so with several replicas a call that reaches another pod fails its run.

### Network discovery provider registration

The chart now registers the network discovery provider as a v2 connector only, under the name `Network-Discovery-Provider-v2`, and no longer registers the deprecated v1 generation. An installation upgraded with the provider enabled keeps its v1 connector `Network-Discovery-Provider` and gains the v2 connector; Core refuses a second connector with the same name, which is why v2 has a name of its own. After the upgrade, approve `Network-Discovery-Provider-v2` under **Connectors**; with `registerConnectors: false`, or if the registration job could not reach Core, register it by hand as the provider's [integration guide](https://github.com/OmniTrustILM/ip-discovery-provider/blob/main/docs/site/integration-guide.md#registering-the-connector) describes. Discoveries can keep using the v1 connector, but a v1 discovery still running when its pod is replaced stays in progress, so let running discoveries finish before `helm upgrade`. Remove the v1 connector in the platform once nothing uses it; the chart does not remove it.

The chart comes from the provider's own repository, `oci://hub.omnitrustregistry.com/ilm-helm/network-discovery-provider`, and its startup and readiness probes use `/v2/health/liveness` and `/v2/health/readiness`, which providers before 1.8.0 do not serve: remove any `networkDiscoveryProvider.image.tag` or `image.digest` pin from an earlier release, and pass your values with `-f` rather than `--reuse-values`, which keeps the 1.7.0 image. A Discovery v2 run needs Core 2.21.0. `networkDiscoveryProvider.autoscaling.enabled: true`, which used to leave the replica count to an autoscaler of your own, now creates the HorizontalPodAutoscaler `network-discovery-provider-hpa`, and its default CPU target needs `image.resources.requests.cpu`. If you set it, remove your own autoscaler and configure the chart's under `autoscaling`. Its object names and selectors are unchanged.

### EJBCA NG connector

With `ejbcaNgConnector.enabled: true`, the chart deploys EJBCA NG connector 1.13.1, the last 1.x release: it applies the discovery filters it ignored before and pages discovery results faster, and its database migrations add an index to the discovery certificate table.

EJBCA NG connector 2.0, a rewrite that keeps no database, is not part of this chart. It does not upgrade 1.x in place: deploy it with its own chart next to 1.x, create the authorities, RA profiles and discoveries on it, then remove 1.x. See [Upgrade notes](https://github.com/OmniTrustILM/ejbca-ng-connector/blob/main/docs/site/deployment.md#upgrade-notes) in the connector's deployment guide.

### Common Credential Provider 1.5.0

The connector's 1.5.0 release adds the secret namespace to the primary key of its database table when it starts. A 1.4.x pod must not run beside it, because it reads and deletes secrets without the namespace. Stop every 1.4.x pod right before `helm upgrade`, after the queue conversion when you run it:

```bash
kubectl scale deployment common-credential-provider-deployment --replicas=0 --namespace <namespace>
kubectl wait --for=delete pod -l app.kubernetes.io/name=common-credential-provider,pod-template-hash --timeout=120s --namespace <namespace>
```

Use your own name in the selector if you changed `commonCredentialProvider.nameOverride`. When several installations share the database, stop the connector in each of them before you upgrade the first one.

`helm upgrade` starts the connector again with its configured replica count. Until then, credentials and secrets it provides are not available. If Argo CD or another tool syncs the release, turn its automatic sync off first, so that it does not start the 1.4.x pods again. For the same reason, do not use `--atomic` (`--rollback-on-failure` in Helm 4) for this upgrade, and do not roll back once 1.5.0 has started: to return to 1.4.x, restore the database backup first.

Its chart is now released from the [connector's repository](https://github.com/OmniTrustILM/common-credential-provider/tree/main/deploy/charts/common-credential-provider). The values under `commonCredentialProvider` keep their names, except that the `autoscaling` block is gone: the chart always sets the replica count, also when a HorizontalPodAutoscaler of your own scales the connector. The resource names and selectors are unchanged.

- Pass your values with `-f` rather than `--reuse-values`, which carries over the old chart's defaults, the 1.4.0 image tag among them.
- `global.replicaCount: 0` now applies to the connector too; before, it fell back to one replica.
- If your values pin `commonCredentialProvider.image.tag` or `commonCredentialProvider.image.digest` to a 1.4.x image, remove the pin in the same upgrade.
- Do not set the new value `commonCredentialProvider.encryptionKey.existingSecret` during this upgrade unless the Secret holds exactly the key the connector already uses. An installation that never set `ENCRYPTION_KEY` uses the connector's built-in key, and a different key makes its stored secrets unreadable. See [Encryption key](https://github.com/OmniTrustILM/common-credential-provider/blob/main/docs/site/deployment.md#encryption-key).

### Keycloak 26.8.4

When internal Keycloak is enabled (`global.keycloak.enabled: true`), this chart upgrades it from 26.4.2 to 26.8.4 using `keycloak-optimized:26.8.4-0`.

Plan authentication downtime. After the queue conversion when you run it, follow the [Keycloak upgrade procedure](https://github.com/OmniTrustILM/helm-charts/blob/main/charts/keycloak-internal/README.md#upgrade) using your ILM release name and values. All old Keycloak pods must be stopped and deleted before the new server migrates the database; the Deployment strategy remains unchanged, so an ordinary rolling `helm upgrade` does not provide this barrier. Back up the database after shutdown and restore the original replica count after the upgrade.

Keycloak's Admin REST API now accepts only access tokens with the `kc-admin-api` client scope. The upgrade adds the scope to every realm and assigns it to Keycloak's own admin clients, which ILM uses. If you call the Admin REST API with a client or service account of your own, assign `kc-admin-api` to that client after the upgrade; otherwise its calls answer 401. For the other changes, see Keycloak's [upgrading guide](https://www.keycloak.org/docs/latest/upgrading/index.html).

### Generated administrator certificate

With `registerAdmin.source=generated`, upgrades now keep the internal admin CA among the trusted certificates. Earlier versions dropped it at the next upgrade, after which the Ingress refused the generated administrator certificate; this upgrade adds it back. With Helm 4, the upgrade can stop on a conflict over the trusted certificates; see [Upgrade failed - conflict on trusted-certificates](./troubleshooting.md#upgrade-failed---conflict-on-trusted-certificates).

Installations with `registerAdmin.source=generated` also failed in the post-install hook: the bundled kubectl image could not create the administrator's PKCS#12 file, so the `admin-secret` Secret was missing. Installs now complete. An upgrade does not create the missing Secret; build the PKCS#12 file from `tls.crt` and `tls.key` of the `admin-certificate-secret` Secret instead.

Core's ServiceAccount is no longer bound to the chart's Role, since Core does not call the Kubernetes API. The Role now renders only with `registerAdmin.enabled` and `registerAdmin.source=generated`, bound to `ilm-register-admin-sa`, the ServiceAccount the administrator registration hook now runs under. If containers you add to Core's pod call the Kubernetes API, bind the rights they need to Core's ServiceAccount yourself.

### OTPKI connector

With `otpkiConnector.enabled: true`, the chart now deploys OTPKI connector 2.x, which works only with OTPKI 2.x. OTPKI 2.x is a fresh installation, so the steps depend on the OTPKI that the connector serves:

- **OTPKI 2.x.** After `helm upgrade`, reconnect the OTPKI `Connector` in the platform. The registration job leaves an existing registration as it is, and the platform learns what a connector supports only when it registers or reconnects it. Until then, it does not follow a request that OTPKI holds for approval and does not offer the connector for discovery.
- **OTPKI 1.0.x.** Before `helm upgrade`, deploy connector 1.1.x outside this chart and change the URL of the OTPKI `Connector` in the platform to that deployment, so that the certificates of the installation stay manageable. Deploy it in another namespace, for example with the standalone `otpki-connector` chart at version 1.1.0, whose resource names are the same as this release's; the URL is then `http://otpki-connector-service.<namespace>:8080`. Keep the login password key setting of the chart's connector, `otpkiConnector.otpki.loginPasswordKey` or the Secret named in `otpkiConnector.existingSecret` copied to that namespace: any other setting makes renewal fail for every existing end entity, see [Password configuration](https://docs.otilm.com/docs/certificate-key/integration-guides/otpki-connector/configure-profiles#password-configuration). Register the chart's connector 2.x by hand under another name, or set `otpkiConnector.enabled: false` if you do not use OTPKI 2.x yet.

The chart comes from the connector's own repository, `oci://hub.omnitrustregistry.com/ilm-helm/otpki-connector`. Its object names and selectors are unchanged. Before the upgrade, check your `otpkiConnector` values:

- Remove any `image.tag` or `image.digest` pin from an earlier release, and pass your complete values with `-f`, including `otpki.loginPasswordKey` or `existingSecret`, rather than `--reuse-values`, which does not take the defaults of the new chart.
- `autoscaling` is no longer supported. With `autoscaling.enabled: true`, the chart left the replica count to an autoscaler of your own; it now always sets the count, which conflicts with an autoscaler. Remove the autoscaler: the connector then runs `global.replicaCount` replicas, 1 by default, like the platform's other components, and its own `replicaCount` does not take precedence. Raising the global count also scales Core and the other components.
- The liveness probe is now enabled by default; `image.probes.liveness.enabled: false` turns it off.

An upgrade now takes every old pod of the connector out of service before it starts new ones, so the connector is unavailable for a short time, also with several replicas. Set `strategy.rollingUpdate` to change this.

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
    COUNT=$(curl -s -u "$AUTH" \
      "http://$RABBIT_HOST:$RABBIT_PORT/api/queues/$(printf '%s' "$VHOST" | sed 's|/|%2F|g')/$QUEUE" \
      | grep -o '"messages":[0-9]*' | head -1 | cut -d: -f2)
    COUNT=${COUNT:-0}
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

Once the script exits, run `helm upgrade` as usual. The API gateway will be restored automatically as part of the upgrade.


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
| Upgrade from previous version | The existing `CZERTAINLY` realm must be renamed and its clients, default role, audience mapper, and built-in client URLs updated to match the new `ILM` identifiers in the realm JSON shipped with this release. Use the provided Python script [update_realm_from_2.17.0_to_2.18.0.py](https://github.com/OmniTrustILM/helm-charts/tree/main/charts/keycloak-internal/scripts/update_realm_from_2.17.0_to_2.18.0.py). The script will prompt you for the Keycloak URL, admin username, and password. It is idempotent (safe to run multiple times) and serves as documentation for the necessary changes — every UUID is preserved, only human-readable identifiers and URLs are updated, so existing users, sessions, group memberships, and client secrets are not affected. |

The script connects via the Keycloak Admin REST API, so it works against any Keycloak (chart-managed or external) and does not depend on any specific database access.

:::info[Upgrading from a chart version older than 2.17.0]
If you are upgrading from a chart version older than 2.17.0, also run the realm-update scripts for each version transition you are crossing, in version order, BEFORE running the rebrand script. Those older scripts target the `CZERTAINLY` realm by name, which only exists until the rebrand-rename completes. The natural order is:

1. [`update_realm_from_2.7.0_to_2.14.0.py`](https://github.com/OmniTrustILM/helm-charts/tree/main/charts/keycloak-internal/scripts/update_realm_from_2.7.0_to_2.14.0.py) — only if upgrading from a chart version earlier than 2.14.0
2. [`update_realm_from_2.14.0_to_2.17.0.py`](https://github.com/OmniTrustILM/helm-charts/tree/main/charts/keycloak-internal/scripts/update_realm_from_2.14.0_to_2.17.0.py) — only if upgrading from a chart version earlier than 2.17.0
3. [`update_realm_from_2.17.0_to_2.18.0.py`](https://github.com/OmniTrustILM/helm-charts/tree/main/charts/keycloak-internal/scripts/update_realm_from_2.17.0_to_2.18.0.py) — always, this is the rebrand-rename script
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

If you apply the rendered manifest out of band (e.g., `helm template ... | kubectl apply -f -`, or via a GitOps tool such as Argo CD or Flux) instead of running `helm upgrade`, the same three cleanups (steps 1–3) are required before re-applying — the constraints are at the Kubernetes API server / Ingress controller / Keycloak layer, not in Helm.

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
| Upgrade from previous version | The OAuth2 `internal` provider is automatically configured. However, changes to the OAuth2 Keycloak client configuration must be applied manually. For a convenient upgrade, use the provided Python script [update_realm_from_2.7.0_to_2.14.0.py](https://github.com/OmniTrustILM/helm-charts/tree/main/charts/keycloak-internal/scripts/update_realm_from_2.7.0_to_2.14.0.py). The script will prompt you for the required parameters and update the Keycloak client configuration. It also serves as a guide and documentation for the necessary changes. |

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
