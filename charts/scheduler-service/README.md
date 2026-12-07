# Scheduler Service - ILM

> This repository is part of the commercial open-source project ILM. You can find more information about the project at [ILM](https://github.com/OmniTrustILM/ilm) repository, including the contribution guide.

This repository contains [Helm](https://helm.sh/) charts as part of the ILM platform.

## Prerequisites
- Kubernetes 1.19+
- Helm 3.8.0+
- PostgreSQL 12+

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
helm show values oci://hub.omnitrustregistry.com/ilm-helm/scheduler-service > values.yaml
```
Now edit the `values.yaml` according to your desired stated, see [Configurable parameters](#configurable-parameters) for more information.

**Install**

For the basic installation, run:
```bash
helm install --namespace ilm -f values.yaml ilm-scheduler-service oci://hub.omnitrustregistry.com/ilm-helm/scheduler-service
```

**Save your configuration**

Always make sure you save the `values.yaml` and all `--set` and `--set-file` options you used. You will need to use the same options when you upgrade to new versions with Helm. In case you are changing the configuration, save the new configuration.

### Upgrade

> **Warning**
> Be sure that you always save your previous configuration!

For upgrading the installation, update your configuration and run:
```bash
helm upgrade --namespace ilm -f values.yaml ilm-scheduler-service oci://hub.omnitrustregistry.com/ilm-helm/scheduler-service
```

### Uninstall

You can use the `helm uninstall` command to uninstall the application:
```bash
helm uninstall --namespace ilm ilm-scheduler-service
```

## Configurable parameters

You can find current values in the [values.yaml](values.yaml).
You can also Specify each parameter using the `--set` or `--set-file` argument to `helm install`.

### Global parameters

Global values are used to define common parameters for the chart and all its sub-charts by exactly the same name.

| Parameter                                 | Default value          | Description                                                        |
|-------------------------------------------|------------------------|--------------------------------------------------------------------|
| global.replicaCount                       | `1`                    | Number of replicas for the application                             |
| global.config.enabled                     | `false`                | Enables global configuration                                       |
| global.image.registry                     | `""`                   | Global docker registry name                                        |
| global.image.repository                   | `""`                   | Global docker image repository name                                |
| global.image.pullSecrets                  | `[]`                   | Global array of secret names for image pull                        |
| global.volumes.ephemeral.type             | `""`                   | Global ephemeral volume type to be used                            |
| global.volumes.ephemeral.sizeLimit        | `""`                   | Global ephemeral volume size limit                                 |
| global.volumes.ephemeral.storageClassName | `""`                   | Global ephemeral volume storage class name for `storage` type      |
| global.volumes.ephemeral.custom           | `{}`                   | Global custom definition of the ephemeral volume for `custom` type |
| global.database.type                      | `""`                   | Type of the database, currently only `postgresql` is supported     |
| global.database.host                      | `""`                   | Host where is the database located                                 |
| global.database.port                      | `""`                   | Port on which is the database listening                            |
| global.database.name                      | `""`                   | Database name                                                      |
| global.database.username                  | `""`                   | Username to access the database                                    |
| global.database.password                  | `""`                   | Password to access the database                                    |
| global.database.pgBouncer.enabled         | `true`                 | Enable pgBouncer for database connection pooling and management    |
| global.database.pgBouncer.host            | `"pg-bouncer-service"` | Host where is the pgBouncer located                                |
| global.database.pgBouncer.port            | `5432`                 | Port on which is the pgBouncer listening                           |
| global.database.socketTimeoutSeconds      | `""`                   | Seconds Core and the scheduler wait for a database reply before they give up on the connection, e.g. `30`; their migrations keep no timeout. See [Database socket timeout](https://github.com/OmniTrustILM/operator/blob/main/docs/site/custom-resources/platform.md#database-socket-timeout) |
| global.messaging.external.enabled         | `false`                | Enable external messaging                                          |
| global.messaging.external.brokerType      | `""`                   | Dialect of the external broker: `rabbitmq` (when empty) or `servicebus`, which sets `BROKER_TYPE` and `BROKER_URL` unless `additionalEnv.variables` sets them |
| global.messaging.external.authentication  | `""`                   | How the scheduler authenticates to Azure Service Bus: `credentials` (when empty) or `entraId`, which passes no messaging username or password |
| global.messaging.external.host            | `""`                   | Host where is the external messaging located                       |
| global.messaging.external.amqp.port       | `""`                   | Port on which is the external messaging listening                  |
| global.messaging.username                 | `""`                   | Username to access the messaging                                   |
| global.messaging.password                 | `""`                   | Password to access the messaging                                   |
| global.initContainers                     | `[]`                   | Global init containers                                             |
| global.sidecarContainers                  | `[]`                   | Global sidecar containers                                          |
| global.additionalVolumes                  | `[]`                   | Global additional volumes                                          |
| global.additionalVolumeMounts             | `[]`                   | Global additional volume mounts                                    |
| global.additionalPorts                    | `[]`                   | Global additional ports                                            |
| global.additionalEnv.variables            | `[]`                   | Global additional environment variables                            |
| global.additionalEnv.secrets              | `[]`                   | Global additional environment secrets                              |
| global.additionalEnv.configMaps           | `[]`                   | Global additional environment config maps                          |

### Local parameters

The following values may be configured:

| Parameter                                    | Default value               | Description                                                                                                                                                                                                                                      |
|----------------------------------------------|-----------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| nameOverride                                 | `scheduler-service`         | Override for the chart name. Used as the `app.kubernetes.io/name` selector label value and as input to the fullname helper. Pinned to keep selectors stable across chart renames; changing this requires manual cleanup of existing Deployments. |
| fullnameOverride                             | `""`                        | Override for the fully qualified app name.                                                                                                                                                                                                       |
| image.registry                               | `hub.omnitrustregistry.com` | Docker registry name for the image                                                                                                                                                                                                               |
| image.repository                             | `ilm`                       | Docker image repository name                                                                                                                                                                                                                     |
| image.name                                   | `scheduler`                 | Docker image name                                                                                                                                                                                                                                |
| image.tag                                    | `1.2.0`                     | Docker image tag                                                                                                                                                                                                                                 |
| image.digest                                 | `""`                        | Docker image digest, will override tag if specified                                                                                                                                                                                              |
| image.pullPolicy                             | `IfNotPresent`              | Image pull policy                                                                                                                                                                                                                                |
| image.pullSecrets                            | `[]`                        | Array of secret names for image pull                                                                                                                                                                                                             |
| image.command                                | `[]`                        | Override the default command                                                                                                                                                                                                                     |
| image.args                                   | `[]`                        | Override the default args                                                                                                                                                                                                                        |
| image.securityContext.runAsNonRoot           | `true`                      | Run the container as non-root user                                                                                                                                                                                                               |
| image.securityContext.readOnlyRootFilesystem | `true`                      | Run the container with read-only root filesystem                                                                                                                                                                                                 |
| image.resources                              | `{}`                        | The resources for the container                                                                                                                                                                                                                  |
| podLabels                                    | `{}`                        | Labels to be added to the pod                                                                                                                                                                                                                    |
| podAnnotations                               | `{}`                        | Annotations to be added to the pod                                                                                                                                                                                                               |
| podSecurityContext                           | `{}`                        | Pod security context                                                                                                                                                                                                                             |
| volumes.ephemeral.type                       | `memory`                    | Ephemeral volume type to be used                                                                                                                                                                                                                 |
| volumes.ephemeral.sizeLimit                  | `"1Mi"`                     | Ephemeral volume size limit                                                                                                                                                                                                                      |
| volumes.ephemeral.storageClassName           | `""`                        | Ephemeral volume storage class name for `storage` type                                                                                                                                                                                           |
| volumes.ephemeral.custom                     | `{}`                        | Custom definition of the ephemeral volume for `custom` type                                                                                                                                                                                      |
| database.type                                | `"postgresql"`              | Type of the database, currently only `postgresql` is supported                                                                                                                                                                                   |
| database.host                                | `"host.docker.internal"`    | Host where is the database located                                                                                                                                                                                                               |
| database.port                                | `5432`                      | Port on which is the database listening                                                                                                                                                                                                          |
| database.name                                | `"ilmdb"`                   | Database name                                                                                                                                                                                                                                    |
| database.username                            | `"ilmuser"`                 | Username to access the database                                                                                                                                                                                                                  |
| database.password                            | `"your-strong-password"`    | Password to access the database                                                                                                                                                                                                                  |
| database.socketTimeoutSeconds                | `""`                        | Database socket timeout in seconds, used when `global.database.socketTimeoutSeconds` is empty |
| logging.level                                | `"INFO"`                    | Allowed values are `"INFO"`, `"DEBUG"`, `"WARN"`, `"TRACE"`                                                                                                                                                                                      |
| service.type                                 | `"ClusterIP"`               | Type of the service that is exposed                                                                                                                                                                                                              |
| service.port                                 | `8080`                      | Port number of the exposed service                                                                                                                                                                                                               |
| javaOpts                                     | `""`                        | Customize Java system properties                                                                                                                                                                                                                 |
| messaging.local.enabled                      | `false`                     | Enable local messaging during testing                                                                                                                                                                                                            |
| messaging.external.enabled                   | `false`                     | Enable external messaging                                                                                                                                                                                                                        |
| messaging.external.brokerType                | `""` | Dialect of the external broker, for the chart used on its own (settable also via global.messaging.external.brokerType) |
| messaging.external.authentication            | `""` | How the scheduler authenticates to Azure Service Bus, for the chart used on its own (settable also via global.messaging.external.authentication). With `entraId`, set `BROKER_AZURE_TENANT_ID`, `BROKER_AZURE_CLIENT_ID` and `BROKER_AZURE_CLIENT_SECRET` through `additionalEnv.variables`, the client secret from a Secret with `valueFrom.secretKeyRef` |
| messaging.external.host                      | `""`                        | Host where is the external messaging located                                                                                                                                                                                                     |
| messaging.external.amqp.port                 | `""`                        | Port on which is the external messaging listening                                                                                                                                                                                                |
| messaging.username                           | `"admin"`                   | Username to access the messaging                                                                                                                                                                                                                 |
| messaging.password                           | `"admin"`                   | Password to access the messaging                                                                                                                                                                                                                 |
| messaging.host                               | `"messaging-service"`       | Host where is the messaging located when using internal messaging. **Change only if you know what you are doing!**                                                                                                                               |
| messaging.amqp.port                          | `5672`                      | Port on which is the messaging listening when using internal messaging. **Change only if you know what you are doing!**                                                                                                                          |
| serviceAccount.create                        | `true`                      | Specifies whether a service account should be created                                                                                                                                                                                            |
| serviceAccount.annotations                   | `{}`                        | Annotations to add to the service account                                                                                                                                                                                                        |
| serviceAccount.name                          | `"scheduler-service-sa"`    | The name of the service account to use. If not set and create is true, a name is generated using the fullname template                                                                                                                           |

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

#### Probes parameters

For mode details about probes, see the [Kubernetes documentation](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/).

| Parameter                                  | Default value | Description                                                                        |
|--------------------------------------------|---------------|------------------------------------------------------------------------------------|
| image.probes.liveness.enabled              | `false`       | Enable/disable liveness probe                                                      |
| image.probes.liveness.custom               | `{}`          | Custom liveness probe command. When defined, it will override the default command  |
| image.probes.liveness.initialDelaySeconds  | `60`          | Initial delay seconds for liveness probe                                           |
| image.probes.liveness.timeoutSeconds       | `5`           | Timeout seconds for liveness probe                                                 |
| image.probes.liveness.periodSeconds        | `10`          | Period seconds for liveness probe                                                  |
| image.probes.liveness.successThreshold     | `1`           | Success threshold for liveness probe                                               |
| image.probes.liveness.failureThreshold     | `3`           | Failure threshold for liveness probe                                               |
| image.probes.readiness.enabled             | `true`        | Enable/disable readiness probe                                                     |
| image.probes.readiness.custom              | `{}`          | Custom readiness probe command. When defined, it will override the default command |
| image.probes.readiness.initialDelaySeconds | `15`          | Initial delay seconds for readiness probe                                          |
| image.probes.readiness.timeoutSeconds      | `5`           | Timeout seconds for readiness probe                                                |
| image.probes.readiness.periodSeconds       | `10`          | Period seconds for readiness probe                                                 |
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

## Existing credential Secret

| Parameter | Default | Description |
| --- | --- | --- |
| `existingSecret` | `""` | Namespace-local Secret containing `dbUsername`, `dbPassword` |

A nonempty name takes precedence over inline credentials and suppresses the matching generated credential Secret. Empty keeps the current generated-Secret behavior. The referenced bundle must exist in the release namespace before the workload starts. Secret contents are not read during rendering; update the workload explicitly after changing external credentials.

## Existing messaging Secret

| Parameter | Default | Description |
| --- | --- | --- |
| `global.messaging.existingSecret` | `""` | Existing shared bundle; takes precedence over the local name |
| `messaging.existingSecret` | `""` | Existing namespace-local messaging bundle |

A selected name suppresses the matching generated messaging Secret. Empty names preserve the current global/local ownership rules. Keep the complete existing key schema: scheduler uses `messaging.username`/`messaging.password`, which it does not read with `authentication: entraId`; provisioning uses `messaging.provisioner.username`/`messaging.provisioner.password` and `messaging.proxy.username`/`messaging.proxy.password`; RabbitMQ uses `messaging.username`, `messaging.password`, `messaging.cookie` and `messaging.definitions.json`. The RabbitMQ definitions key contains the complete definitions JSON. The Helm connection test also consumes referenced credentials. Existing Secrets must be ready before starting workloads; external credential changes require an explicit rollout.

When `messaging.local: true` enables the embedded RabbitMQ chart, use `global.messaging.existingSecret` so the client and broker share the same bundle. A local-only reference is rejected in that composition; `messaging.existingSecret` remains available for clients using an external broker.

With `global.config.enabled: true`, select `global.messaging.existingSecret` for shared ownership. A local-only name is rejected in this mode. Pin the chart version explicitly when using these references; chart-only packaging suffixes are SemVer prerelease identifiers.
