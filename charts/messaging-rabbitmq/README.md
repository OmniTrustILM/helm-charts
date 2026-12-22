# Messaging - RabbitMQ - ILM

> This repository is part of the commercial open-source project ILM. You can find more information about the project at [ILM](https://github.com/OmniTrustILM/ilm) repository, including the contribution guide.

This repository contains [Helm](https://helm.sh/) charts as part of the ILM platform.

## Prerequisites
- Kubernetes 1.19+
- Helm 3.8.0+
- PV provisioner support in the underlying infrastructure

## Using this Chart

### Installation

**Create namespace**

We’ll need to define a Kubernetes namespace where the resources created by the Chart should be installed:
```bash
kubectl create namespace ilm
```

**Create `values.yaml`**

> **Note**
> You can also use `--set` options for the helm to apply configuration for the chart.

Copy the default `values.yaml` from the Helm chart and modify the values accordingly:
```bash
helm show values oci://hub.omnitrustregistry.com/ilm-helm/messaging-rabbitmq > values.yaml
```
Now edit the `values.yaml` according to your desired stated, see [Configurable parameters](#configurable-parameters) for more information.

**Install**

For the basic installation, run:
```bash
helm install --namespace ilm -f values.yaml ilm-messaging-rabbitmq oci://hub.omnitrustregistry.com/ilm-helm/messaging-rabbitmq
```

**Save your configuration**

Always make sure you save the `values.yaml` and all `--set` and `--set-file` options you used. You will need to use the same options when you upgrade to new versions with Helm. In case you are changing the configuration, save the new configuration.

### Upgrade

> **Warning**
> Be sure that you always save your previous configuration!

> **Warning**
> A saved `values.yaml` contains the image tag of the version it was saved from. Before upgrading to chart version 4.4.2, remove `image.tag` and `image.digest` from it, or set them to RabbitMQ 4.4.2. When a digest is set, it is used instead of the tag. The broker configuration of this chart has a setting that RabbitMQ 4.2 does not know, and a 4.2 broker does not start with it. Remove `curl.image.tag` as well to use the new curl image.

For upgrading the installation, update your configuration and run:
```bash
helm upgrade --namespace ilm -f values.yaml ilm-messaging-rabbitmq oci://hub.omnitrustregistry.com/ilm-helm/messaging-rabbitmq
```

Before you upgrade a broker from before ILM 2.21.0, see [Converting to quorum queues](#converting-to-quorum-queues).

### Converting to quorum queues

Since ILM 2.21.0, the chart declares ILM's queues as quorum queues, and the volume defaults to 1Gi. RabbitMQ cannot change the type of an existing queue, and Kubernetes cannot change the StatefulSet's start order or volume template, so convert a broker from an earlier version before you upgrade it. Run [`scripts/update_messaging_from_2.20.0_to_2.21.0.py`](scripts/update_messaging_from_2.20.0_to_2.21.0.py) as described in [Quorum queues](../ilm/docs/upgrading.md#quorum-queues), then upgrade right away. The script also works for ILM 2.19.0.

**What the script does.** It stops the API gateway and the scheduler, waits until ILM's queues and the queues of the remote proxies are empty, and stops provisioning and Core. It then creates the queues again as quorum queues with their bindings and starts the components. Finally, it grows the broker volumes to 1Gi where their StorageClass allows it, and deletes the StatefulSet without its pods, so that the upgrade can create it again. The broker keeps its node name and data.

- The proxies stay connected, but their health checks and other messages fail until ILM runs again.
- A proxy's queue empties only while the proxy is connected. The script names a queue that does not empty.
- A message that the broker cannot route during the conversion waits in a queue `ilm-conversion.<exchange>`. The script deletes that queue at the end, unless it still holds a message that nothing routes.
- A broker without persistence (`persistence.enabled: false`) loses the queues and bindings that provisioning created whenever it restarts, so also during this upgrade.

**If the script stops.** When a queue does not empty in time, or a new message arrives after the last check, the script starts the components again and changes nothing. After a later failure or an interruption, the components stay stopped: fix the cause and run the script again in the same directory to finish.

**Options:**

| Option | Use it when |
|---|---|
| `--vhost` | the virtual host (`global.messaging.virtualHost`) is not `/` |
| `--exchange`, `--proxy-exchange` | the exchanges are not `ilm` and `ilm-proxy`, for example `czertainly` and `czertainly-proxy` from before ILM 2.19.0. The proxy exchange is `provisioningRabbitMq.bootstrap.proxy.exchange`. |
| `--ilm-namespace` | the broker runs in another namespace than ILM |
| `--drain-timeout` | the queues need more than ten minutes to empty (in seconds) |

#### Your own messaging Secret

With `global.messaging.existingSecret`, the broker loads its definitions from your Secret, which the chart does not change. Convert the definitions after the queues, so that a rebuilt broker creates quorum queues too:

```bash
(umask 077
 kubectl get secret <your-secret> --namespace <namespace> -o jsonpath='{.data.messaging\.definitions\.json}' \
  | base64 -d \
  | jq '.vhosts |= map(.metadata.default_queue_type = "quorum")
        | .queues |= map(.arguments += {"x-queue-type": "quorum", "x-delivery-limit": -1})' \
  > definitions.json)
```

Store `definitions.json` as the `messaging.definitions.json` key of your Secret with the tool that manages it, then delete the file: it contains the broker users' passwords.

#### Several broker nodes

Before ILM 2.21.0, broker nodes beyond the first never joined it, and one that did start ran as a broker of its own. The script then changes nothing and names those pods. Check the queues of each of them:

```bash
kubectl exec <pod> --namespace <namespace> -c rabbitmq -- rabbitmqctl list_queues -p <vhost> name messages
```

When a queue there holds messages, let Core consume them, or move them to the same queue on `messaging-statefulset-0`, for example with the [Shovel](https://www.rabbitmq.com/docs/shovel) plugin. When all those queues are empty, scale the broker down to its first node and delete the volumes of every node beyond the first:

```bash
kubectl scale statefulset messaging-statefulset --replicas=1 --namespace <namespace>
kubectl delete pvc data-messaging-statefulset-<n> --namespace <namespace>
```

Then run the script again. Before you upgrade, set `replicaCount` (`messagingService.replicaCount` in the ILM chart) to 3 or 5; the upgrade starts the other nodes with empty volumes, and they join the cluster.

### Running a cluster

Run one, three or five nodes: with two, the queues stop when either node does. With three or more, each queue has three members and survives the loss of one node.

- Before maintenance on a node, check with `rabbitmq-queues check_if_node_is_quorum_critical` that it can be stopped.
- A stopping node waits until every queue keeps its majority without it, for up to `terminationGracePeriodSeconds` less a minute for its shutdown.
- Removing nodes later needs manual steps for each of them; see [Clustering](https://www.rabbitmq.com/docs/clustering).

ILM's own queues have no delivery limit, so a message that keeps failing is delivered again. The queues that provisioning creates for proxies and Core instances have RabbitMQ's default limit of 20 deliveries.

### Uninstall

You can use the `helm uninstall` command to uninstall the application:
```bash
helm uninstall --namespace ilm ilm-messaging-rabbitmq
```

## Configurable parameters

You can find current values in the [values.yaml](values.yaml).
You can also Specify each parameter using the `--set` or `--set-file` argument to `helm install`.

### Global parameters

Global values are used to define common parameters for the chart and all its sub-charts by exactly the same name.

| Parameter                                 | Default value | Description                                                           |
|-------------------------------------------|---------------|-----------------------------------------------------------------------|
| global.replicaCount                       | `1`           | Not used by the broker; see `replicaCount`                            |
| global.config.enabled                     | `false`       | Enables global configuration                                          |
| global.image.registry                     | `""`          | Global docker registry name                                           |
| global.image.repository                   | `""`          | Global docker image repository name                                   |
| global.image.pullSecrets                  | `[]`          | Global array of secret names for image pull                           |
| global.volumes.ephemeral.type             | `""`          | Global ephemeral volume type to be used                               |
| global.volumes.ephemeral.sizeLimit        | `""`          | Global ephemeral volume size limit                                    |
| global.volumes.ephemeral.storageClassName | `""`          | Global ephemeral volume storage class name for `storage` type         |
| global.volumes.ephemeral.custom           | `{}`          | Global custom definition of the ephemeral volume for `custom` type    |
| global.messaging.remoteAccess             | `false`       | Enable remote access to messaging service                             |
| global.messaging.username                 | `""`          | Username to access the messaging                                      |
| global.messaging.password                 | `""`          | Password to access the messaging                                      |
| global.httpProxy                          | `""`          | Proxy to be used to access external resources through http            |
| global.httpsProxy                         | `""`          | Proxy to be used to access external resources through https           |
| global.noProxy                            | `""`          | Defines list of external resources that should not use proxy settings |
| global.initContainers                     | `[]`          | Global init containers                                                |
| global.sidecarContainers                  | `[]`          | Global sidecar containers                                             |
| global.additionalVolumes                  | `[]`          | Global additional volumes                                             |
| global.additionalVolumeMounts             | `[]`          | Global additional volume mounts                                       |
| global.additionalPorts                    | `[]`          | Global additional ports                                               |
| global.additionalEnv.variables            | `[]`          | Global additional environment variables                               |
| global.additionalEnv.secrets              | `[]`          | Global additional environment secrets                                 |
| global.additionalEnv.configMaps           | `[]`          | Global additional environment config maps                             |

### Local parameters

The following values may be configured:

| Parameter                                    | Default value             | Description                                                                                                            |
|----------------------------------------------|---------------------------|------------------------------------------------------------------------------------------------------------------------|
| nameOverride                                 | `messaging-rabbitmq`                      | Override for the chart name. Used as the `app.kubernetes.io/name` selector label value and as input to the fullname helper. Pinned to keep selectors stable across chart renames; changing this requires manual cleanup of existing Deployments. |
| fullnameOverride                             | `""`                                      | Override for the fully qualified app name.                                                                             |
| replicaCount                                 | `1`                       | Number of broker nodes: 1, 3 or 5                                                                                      |
| terminationGracePeriodSeconds                | `600`                     | Grace period of a stopping node; all but its last 60 seconds are spent waiting for every quorum queue to keep a majority |
| image.registry                               | `hub.omnitrustregistry.com`               | Docker registry name for the image                                                                                     |
| image.repository                             | `ilm`              | Docker image repository name                                                                                           |
| image.name                                   | `rabbitmq`     | Docker image name                                                                                                      |
| image.tag                                    | `4.4.2`                   | Docker image tag                                                                                                       |
| image.digest                                 | `""`                      | Docker image digest, will override tag if specified                                                                    |
| image.pullPolicy                             | `IfNotPresent`            | Image pull policy                                                                                                      |
| image.pullSecrets                            | `[]`                      | Array of secret names for image pull                                                                                   |
| image.command                                | `[]`                      | Override the default command                                                                                           |
| image.args                                   | `[]`                      | Override the default args                                                                                              |
| image.securityContext.runAsNonRoot           | `true`                    | Run the container as non-root user                                                                                     |
| image.securityContext.readOnlyRootFilesystem | `true`                    | Run the container with read-only root filesystem                                                                       |
| image.resources                              | `{}`                      | The resources for the container                                                                                        |
| podLabels                                    | `{}`                      | Additional labels for the pod                                                                                          |
| podAnnotations                               | `{}`                      | Additional annotations for the pod                                                                                     |
| podSecurityContext.fsGroup                   | `999`                     | File system group for the pod                                                                                          |
| volumes.ephemeral.type                       | `memory`                  | Ephemeral volume type to be used                                                                                       |
| volumes.ephemeral.sizeLimit                  | `"1Mi"`                   | Ephemeral volume size limit                                                                                            |
| volumes.ephemeral.storageClassName           | `""`                      | Ephemeral volume storage class name for `storage` type                                                                 |
| volumes.ephemeral.custom                     | `{}`                      | Custom definition of the ephemeral volume for `custom` type                                                            |
| logging.level                                | `"info"`                  | Allowed values are `info`, `error`, `warning`, `deubg`                                                                 |
| service.client.type                          | `"ClusterIP"`             | Type of the service that is exposed                                                                                    |
| service.client.http.port                     | `15672`                   | Http port number of the exposed service                                                                                |
| service.client.amqp.port                     | `5672`                    | Amqp port number of the exposed service                                                                                |
| serviceAccount.create                        | `true`                    | Specifies whether a service account should be created                                                                  |
| serviceAccount.annotations                   | `{}`                      | Annotations to add to the service account                                                                              |
| serviceAccount.name                          | `"messaging-rabbitmq-sa"` | The name of the service account to use. If not set and create is true, a name is generated using the fullname template |

#### Customization parameters

| Parameter                | Default value | Description                        |
|--------------------------|---------------|------------------------------------|
| initContainers           | `[]`          | Init containers                    |
| sidecarContainers        | `[]`          | Sidecar containers                 |
| additionalVolumes        | `[]`          | Additional volumes                 |
| additionalVolumeMounts   | `[]`          | Additional volume mounts           |
| additionalPorts          | `[]`          | Additional ports                   |
| additionalEnv.variables  | `[]`          | Additional environment variables   |
| additionalEnv.secrets    | `[]`          | Additional environment secrets     |
| additionalEnv.configMaps | `[]`          | Additional environment config maps |

#### RabbitMQ associated parameters

| Parameter                        | Default value                                           | Description                                               |
|----------------------------------|---------------------------------------------------------|-----------------------------------------------------------|
| service.headless.epmd.port       | `4369`                                                  | EPMD Discovery service port                               |
| service.headless.clusterRpc.port | `25672`                                                 | Cluster RPC service port                                  |
| persistence.enabled              | `true`                                                  | Enable persistence for RabbitMQ                           |
| persistence.storageClassName     | `""`                                                    | Storage class name for RabbitMQ persistence               |
| persistence.selector             | `{}`                                                    | Selector for dynamic provisioning of RabbitMQ persistence |
| persistence.accessModes          | `["ReadWriteOnce"]`                                     | Access mode for RabbitMQ persistence                      |
| persistence.existingClaim        | `""`                                                    | Existing claim name for RabbitMQ persistence              |
| persistence.size                 | `1Gi`                                                   | Size for RabbitMQ persistence                             |
| persistence.annotations          | `{}`                                                    | Annotations for RabbitMQ persistence                      |
| messaging.remoteAccess           | `false`                                                 | Enable remote access to messaging service                 |
| messaging.username               | `"admin"`                                               | Username to access the messaging                          |
| messaging.password               | `"admin"`                                               | Password to access the messaging                          |
| messaging.erlang.cookie          | `"c4eGHK4gM3v+5BHTFkGaRzqNQu0JcokVJkFK7CmJ"`            | Erlang cookie for RabbitMQ cluster communication          |
| messaging.plugins.enabled        | `"[rabbitmq_peer_discovery_k8s, rabbitmq_management]."` | Enabled plugins for RabbitMQ cluster                      |

#### Probes parameters

For mode details about probes, see the [Kubernetes documentation](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/).

| Parameter                                  | Default value | Description                                                                        |
|--------------------------------------------|---------------|------------------------------------------------------------------------------------|
| image.probes.liveness.enabled              | `false`       | Enable/disable liveness probe                                                      |
| image.probes.liveness.custom               | `{}`          | Custom liveness probe command. When defined, it will override the default command  |
| image.probes.liveness.initialDelaySeconds  | `120`         | Initial delay seconds for liveness probe                                           |
| image.probes.liveness.timeoutSeconds       | `20`          | Timeout seconds for liveness probe                                                 |
| image.probes.liveness.periodSeconds        | `30`          | Period seconds for liveness probe                                                  |
| image.probes.liveness.successThreshold     | `1`           | Success threshold for liveness probe                                               |
| image.probes.liveness.failureThreshold     | `6`           | Failure threshold for liveness probe                                               |
| image.probes.readiness.enabled             | `true`        | Enable/disable readiness probe                                                     |
| image.probes.readiness.custom              | `{}`          | Custom readiness probe. When defined, it replaces the default check of the AMQP port |
| image.probes.readiness.initialDelaySeconds | `10`          | Initial delay seconds for readiness probe                                          |
| image.probes.readiness.timeoutSeconds      | `20`          | Timeout seconds for readiness probe                                                |
| image.probes.readiness.periodSeconds       | `30`          | Period seconds for readiness probe                                                 |
| image.probes.readiness.successThreshold    | `1`           | Success threshold for readiness probe                                              |
| image.probes.readiness.failureThreshold    | `3`           | Failure threshold for readiness probe                                              |
| image.probes.startup.enabled               | `true`        | Enable/disable startup probe                                                       |
| image.probes.startup.custom                | `{}`          | Custom startup probe command. When defined, it will override the default command   |
| image.probes.startup.initialDelaySeconds   | `15`          | Initial delay seconds for startup probe                                            |
| image.probes.startup.timeoutSeconds        | `5`           | Timeout seconds for startup probe                                                  |
| image.probes.startup.periodSeconds         | `10`          | Period seconds for startup probe                                                   |
| image.probes.startup.successThreshold      | `1`           | Success threshold for startup probe                                                |
| image.probes.startup.failureThreshold      | `45`          | Failure threshold for startup probe                                                |

### Additional parameters

Additional parameters may be found in the [values.yaml](values.yaml) and dependencies.
See dependent charts for the description of available parameters.

## Persistence

The [RabbitMQ image](https://hub.docker.com/_/rabbitmq) stores the RabbitMQ data and configurations at the `/var/lib/rabbitmq/` path of the container.

By default, the volume is created using dynamic volume provisioning. However, an existing `PersistentVolumeClaim` can be used, or persistence can be turned off.

### Using existing PersistentVolumeClaim

To use an existing `PersistentVolumeClaim`, specify the `persistence.existingClaim` parameter.

### Disabling persistence

Persistence can be disabled by setting the `persistence.enabled` parameter to `false`.

### Global persistence configuration

When the global configuration is enabled, meaning that this chart is used with the complete ILM deployment, the persistence is managed globally by the umbrella chart. In this case, the local persistence configuration is ignored.

## Existing messaging Secret

| Parameter | Default | Description |
| --- | --- | --- |
| `global.messaging.existingSecret` | `""` | Existing shared bundle; takes precedence over the local name |
| `messaging.existingSecret` | `""` | Existing namespace-local messaging bundle |

A selected name suppresses the matching generated messaging Secret. Empty names preserve the current global/local ownership rules. Keep the complete existing key schema: scheduler uses `messaging.username`/`messaging.password`; provisioning uses `messaging.provisioner.username`/`messaging.provisioner.password` and `messaging.proxy.username`/`messaging.proxy.password`; RabbitMQ uses `messaging.username`, `messaging.password`, `messaging.cookie` and `messaging.definitions.json`. The RabbitMQ definitions key contains the complete definitions JSON. The Helm connection test also consumes referenced credentials. Existing Secrets must be ready before starting workloads; external credential changes require an explicit rollout.

With `global.config.enabled: true`, select `global.messaging.existingSecret` for shared ownership. A local-only name is rejected in this mode. Pin the chart version explicitly when using these references; chart-only packaging suffixes are SemVer prerelease identifiers.
