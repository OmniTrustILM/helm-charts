---
sidebar_position: 2
---

# Configurable parameters

You can also Specify each parameter using the `--set` or `--set-file` argument to `helm install`.

## Global parameters

Global values are used to define common parameters for the chart and all its sub-charts by exactly the same name.

| Parameter                                   | Default value          | Description                                                           |
|---------------------------------------------|------------------------|-----------------------------------------------------------------------|
| global.replicaCount                         | `1`                    | Number of replicas for the application. Set it to `""` to use the `replicaCount` of each component; `null` is refused |
| global.config.enabled                       | `true`                 | Enables global configuration                                          |
| global.image.registry                       | `""`                   | Global docker registry name                                           |
| global.image.repository                     | `""`                   | Global docker image repository name                                   |
| global.image.pullSecrets                    | `[]`                   | Global array of secret names for image pull                           |
| global.volumes.ephemeral.type               | `""`                   | Global ephemeral volume type to be used                               |
| global.volumes.ephemeral.sizeLimit          | `""`                   | Global ephemeral volume size limit                                    |
| global.volumes.ephemeral.storageClassName   | `""`                   | Global ephemeral volume storage class name for `storage` type         |
| global.volumes.ephemeral.custom             | `{}`                   | Global custom definition of the ephemeral volume for `custom` type    |
| global.database.type                        | `""`                   | Type of the database, currently only `postgresql` is supported        |
| global.database.host                        | `""`                   | Host where is the database located                                    |
| global.database.port                        | `""`                   | Port on which is the database listening                               |
| global.database.name                        | `""`                   | Database name                                                         |
| global.database.username                    | `""`                   | Username to access the database                                       |
| global.database.password                    | `""`                   | Password to access the database                                       |
| global.database.pgBouncer.enabled           | `true`                 | Enable pgBouncer for database connection pooling and management       |
| global.database.pgBouncer.host              | `"pg-bouncer-service"` | Host where is the pgBouncer located                                   |
| global.database.pgBouncer.port              | `5432`                 | Port on which is the pgBouncer listening                              |
| global.database.socketTimeoutSeconds        | `""`                   | Seconds Core and the scheduler wait for a database reply before they give up on the connection, e.g. `30`; their migrations keep no timeout. See [Database socket timeout](https://github.com/OmniTrustILM/operator/blob/main/docs/site/custom-resources/platform.md#database-socket-timeout) |
| global.trusted.certificates                 | `""`                   | List of additional CA certificates that should be trusted             |
| global.trusted.platformSecret               | `true`                 | Components without trusted certificates of their own read the Secret `trusted-certificates`. It holds `global.trusted.certificates`, or `core.trusted.certificates` when the global value is empty |
| global.httpProxy                            | `""`                   | Proxy to be used to access external resources through http            |
| global.httpsProxy                           | `""`                   | Proxy to be used to access external resources through https           |
| global.noProxy                              | `""`                   | Defines list of external resources that should not use proxy settings |
| global.hostName                             | `""`                   | Global hostname of the running instance                               |
| global.apiGateway.enabled                   | `true`                 | Installs the API gateway, Kong. With `false`, set [`gatewayApi.enabled`](#httproute-for-the-gateway-api) to route the public paths from a Gateway of yours, or route them to the services yourself, see [Public Routes](https://docs.otilm.com/docs/certificate-key/installation-guide/deployment/routes). `apiGateway.enabled` has no effect |
| global.feAdministrator.enabled              | `true`                 | Installs the administrator UI and its route in the API gateway. With `apiGateway.config.custom`, remove the route from your configuration yourself. `feAdministrator.enabled` has no effect |
| global.feAdministrator.postLogoutUrl        | `""`                   | Address after sign-out, for a UI that is served from another address, for example `https://ilm-ui.example.com/`. When it is empty, the address is `https://<global.hostName>/administrator/`. Core registers it and the bundled Keycloak allows it. For a running installation, see [Address after sign-out](./upgrading.md#address-after-sign-out) |
| global.keycloak.enabled                     | `false`                | Enables internal Keycloak for authentication                          |
| global.keycloak.clientSecret                | `""`                   | Keycloak OIDC client secret to be used internally                     |
| global.mcp.enabled                          | `false`                | Installs the MCP server, see [MCP server parameters](#mcp-server-parameters) |
| global.mcp.identity.mode                    | `managed`              | `managed`: MCP's users sign in through the bundled Keycloak; `external`: through the provider set in `mcpServer.security` |
| global.mcp.clientSecret                     | `""`                   | MCP's client secret in either identity mode, rendered into the Secret `mcp-server-secret`; or reference an existing Secret instead, with `global.mcp.clientSecretRef` in `managed` mode (see [Existing credential bundles](#existing-credential-bundles)) or `mcpServer.security.clientSecretRef` in `external` mode |
| global.mcp.cimd.enabled                     | `true`                 | Managed MCP: lets clients such as Claude Code and the hosted Claude apps sign in with their Client ID Metadata Document, without a registered client |
| global.mcp.delegation.group                 | `""`                   | Managed MCP: lets MCP act only for the members of this group; empty lets it act for every user |
| global.messaging.external.enabled           | `false`                | Enable external messaging                                             |
| global.messaging.external.brokerType        | `""`                   | Dialect of the external broker: `rabbitmq` (when empty) or `servicebus`, see [Azure Service Bus](#azure-service-bus) |
| global.messaging.external.authentication    | `""`                   | How Core, the scheduler and the time-quality monitor authenticate to Azure Service Bus: `credentials` (when empty) or `entraId`, see [Azure Service Bus](#azure-service-bus) |
| global.messaging.external.host              | `""`                   | Host where is the external messaging located                          |
| global.messaging.external.amqp.port         | `""`                   | Port on which is the external messaging listening                     |
| global.messaging.remoteAccess               | `false`                | Enable remote access to messaging service                             |
| global.messaging.username                   | `""`                   | Username to access the messaging                                      |
| global.messaging.password                   | `""`                   | Password to access the messaging                                      |
| global.messaging.coreUsername               | `""`                   | Username for Core service RabbitMQ user                               |
| global.messaging.corePassword               | `""`                   | Password for Core service RabbitMQ user                               |
| global.messaging.provisionerUsername        | `""`                   | Username for Provisioner service RabbitMQ user                        |
| global.messaging.provisionerPassword        | `""`                   | Password for Provisioner service RabbitMQ user                        |
| global.messaging.proxyUsername              | `""`                   | Username for Proxy service RabbitMQ user                              |
| global.messaging.proxyPassword              | `""`                   | Password for Proxy service RabbitMQ user                              |
| global.messaging.timeQualityMonitorUsername | `""`                   | Username for Time Quality Monitor RabbitMQ user; not used with `global.messaging.external.authentication: entraId` |
| global.messaging.timeQualityMonitorPassword | `""`                   | Password for Time Quality Monitor RabbitMQ user; not used with `global.messaging.external.authentication: entraId` |
| global.messaging.virtualHost                | `""`                   | RabbitMQ virtual host used by ILM services                            |
| global.messaging.timeQuality.enabled        | `false`                | Enable Core's time-quality messaging integration (independent of the time-quality-monitor sidecar) |
| global.auth.header.certificate              | `""`                   | Name of the header that contains the client certificate. When it is empty, the name is `ssl-client-cert`. Core and the gateway read it, and the gateway restarts automatically when its configuration contains the name and the name changes |
| global.provisioning.rabbitMq.enabled        | `false`                | Installs the bundled provisioning service, which needs a RabbitMQ broker |
| global.provisioning.apiUrl                  | `""`                   | URL of an external queue provisioning API; when empty and `global.provisioning.rabbitMq.enabled` is `true`, the in-cluster service is used. Only the `global.provisioning.queue.*` values take effect when `global.proxy.enabled: true` (consumed by the queue-provisioning init container); `apiUrl` and `apiKey` are used by Core regardless. |
| global.provisioning.apiKey                  | `""`                   | API key for the external provisioning API, sent as the `X-API-Key` header |
| global.provisioning.trustedCertificates.enabled | `false` | Lets Core manage platform trust through the provisioning service. Set by the SaaS tenant deployment; leave `false` on self-hosted installs. Rendered as the `PROVISIONING_TRUSTED_CERTIFICATES_ENABLED` environment variable on Core. |
| global.provisioning.queue.exchange          | `"ilm-proxy"`          | Destination the per-instance queue is bound under, as understood by the provisioning service in use |
| global.provisioning.queue.routingKey        | `"proxymessage.*.${HOSTNAME}"` | Binding routing key; the literal `${HOSTNAME}` token is replaced with the pod name wherever it appears in the request body, not only in this field |
| global.provisioning.queue.properties        | `[{name: x-expires, value: 1800000}]` | List of `name`/`value` queue arguments forwarded verbatim to the provisioning API; the chart does not interpret them, and valid arguments are defined by the provisioning service implementation. A service ignores arguments it does not recognise and falls back to its own defaults, so a deployment using a different service should set its own entries rather than rely on the default. Being a list, setting it **replaces** the default outright; use `[]` to send no arguments (setting it to `null` does not work — Helm discards nulls while merging, restoring the default). The literal `${HOSTNAME}` token, if present in a value, is replaced with the pod name the same as elsewhere in the body. Sent only when the queue is created and not reconciled by the chart afterwards; the effect of changing them against an existing queue (e.g. with a stable pod name under `core.workloadType: StatefulSet`) is defined by the provisioning service |
| global.proxy.enabled                        | `false`                | Enable proxy-specific support in Core and FE Administrator            |
| global.admin.username                       | `""`                   | Initial administrator username                                        |
| global.admin.password                       | `""`                   | Initial administrator password                                        |
| global.admin.name                           | `""`                   | Initial administrator first name                                      |
| global.admin.surname                        | `""`                   | Initial administrator last name                                       |
| global.admin.email                          | `""`                   | Initial administrator email                                           |
| global.initContainers                       | `[]`                   | Global init containers                                                |
| global.sidecarContainers                    | `[]`                   | Global sidecar containers                                             |
| global.additionalVolumes                    | `[]`                   | Global additional volumes                                             |
| global.additionalVolumeMounts               | `[]`                   | Global additional volume mounts                                       |
| global.additionalPorts                      | `[]`                   | Global additional ports                                               |
| global.additionalEnv.variables              | `[]`                   | Global additional environment variables                               |
| global.additionalEnv.secrets                | `[]`                   | Global additional environment secrets                                 |
| global.additionalEnv.configMaps             | `[]`                   | Global additional environment config maps                             |

## Core parameters

Core has its own [chart](https://github.com/OmniTrustILM/core/tree/main/deploy/charts/core), which is a dependency of the ILM chart. Its values are under the key `core`. To convert a values file from a version before 2.22.0, see [Changed values](./upgrading.md#changed-values).

| Parameter                                         | Default value               | Description |
|---------------------------------------------------|-----------------------------|-------------|
| core.replicaCount                                 | `1`                         | Number of replicas, used when `global.replicaCount` is not set |
| core.autoscaling.enabled                          | `false`                     | Leaves the number of replicas out of the workload, so that an autoscaler of your own can control it. The chart does not create an autoscaler |
| core.autoscaling.maxReplicas                      | `100`                       | Highest number of replicas of your autoscaler. With `core.autoscaling.enabled`, a value above `1` counts as more than one replica, which `core.platformInstanceId` does not allow |
| core.nodeSelector                                 | `{}`                        | Labels of the nodes that Core's pods may run on |
| core.tolerations                                  | `[]`                        | Node taints that Core's pods tolerate |
| core.affinity                                     | `{}`                        | Affinity rules of Core's pods |
| core.service.type                                 | `ClusterIP`                 | Type of the Service of Core |
| core.service.port                                 | `8080`                      | Port of the Service and of the container of Core |
| core.database.type                                | `"postgresql"`              | Type of the database, currently only `postgresql` is supported |
| core.database.host                                | `"host.docker.internal"`    | Host where is the database located |
| core.database.port                                | `5432`                      | Port on which is the database listening |
| core.database.name                                | `"ilmdb"`                   | Database name |
| core.database.username                            | `"ilmuser"`                 | Username to access the database |
| core.database.password                            | `"your-strong-password"`    | Password to access the database |
| core.database.socketTimeoutSeconds                | `""`                        | Core's database socket timeout in seconds, used when `global.database.socketTimeoutSeconds` is empty |
| core.trusted.certificates                         | `""`                        | CA certificates that the platform trusts, in PEM format. Required when `global.trusted.certificates` is empty and the demo is off |
| core.demo.enabled                                 | `false`                     | Uses a test CA and a test administrator where no certificate is set. Their private keys are public, so never use it in production. To sign in as the test administrator with CA certificates of your own, add the test CA to them |
| core.image.registry                               | `hub.omnitrustregistry.com` | Docker registry name for the image |
| core.image.repository                             | `ilm`                       | Docker image repository name |
| core.image.name                                   | `core`                      | Docker image name |
| core.image.tag                                    | `2.21.0`                    | Docker image tag |
| core.image.digest                                 | `""`                        | Docker image digest, will override tag if specified |
| core.image.pullPolicy                             | `IfNotPresent`              | Image pull policy |
| core.image.pullSecrets                            | `[]`                        | Array of secret names for image pull |
| core.image.command                                | `[]`                        | Override the default command |
| core.image.args                                   | `[]`                        | Override the default args |
| core.image.securityContext.runAsNonRoot           | `true`                      | Run the container as non-root user |
| core.image.securityContext.readOnlyRootFilesystem | `true`                      | Run the container with read-only root filesystem |
| core.image.resources                              | `{}`                        | The resources for the container |
| core.podLabels                                    | `{}`                        | Additional labels for the pod |
| core.podAnnotations                               | `{}`                        | Additional annotations for the pod |
| core.podSecurityContext                           | `{}`                        | Pod security context |
| core.volumes.ephemeral.type                       | `memory`                    | Ephemeral volume type to be used |
| core.volumes.ephemeral.sizeLimit                  | `"1Mi"`                     | Ephemeral volume size limit |
| core.volumes.ephemeral.storageClassName           | `""`                        | Ephemeral volume storage class name for `storage` type |
| core.volumes.ephemeral.custom                     | `{}`                        | Custom definition of the ephemeral volume for `custom` type |
| core.registerAdmin.enabled                        | `true`                      | Whether the administrator should be registered |
| core.registerAdmin.source                         | `external`                  | Source of the administrator certificate: <ul> <li>`external` means that the certificate is provided in `core.registerAdmin.admin.certificate`</li> <li>`generated` generates an internal admin CA and issues the administrator certificate from it</li> </ul> |
| core.registerAdmin.admin.certificate              | `""`                        | Administrator certificate in PEM format. Required with `core.registerAdmin.source: external`, unless the demo is on |
| core.registerAdmin.admin.description              | `"ILM Admin"`               | Description for the administrator |
| core.registerAdmin.admin.username                 | `"ilm-admin"`               | Initial administrator username |
| core.registerAdmin.admin.password                 | `"your-strong-password"`    | Initial administrator password |
| core.registerAdmin.admin.name                     | `"admin"`                   | Initial administrator first name |
| core.registerAdmin.admin.surname                  | `"admin"`                   | Initial administrator last name |
| core.registerAdmin.admin.email                    | `"admin@ilm.local"`         | Initial administrator email |
| core.logging.level                                | `"INFO"`                    | Allowed values are `"INFO"`, `"DEBUG"`, `"WARN"`, `"TRACE"` |
| core.logging.format                               | `""`                        | Format of Core's console log (`PLATFORM_LOG_FORMAT`): `"text"`, or one JSON object per line with `"ecs"` or `"logstash"`. Empty keeps Core's default, `"text"` |
| core.messaging.external.enabled                   | `false`                     | Enable external messaging |
| core.messaging.external.host                      | `""`                        | Host where is the external messaging located |
| core.messaging.external.amqp.port                 | `""`                        | Port on which is the external messaging listening |
| core.messaging.remoteAccess                       | `false`                     | Enable remote access to messaging service |
| core.messaging.username                           | `"admin"`                   | Username to access the messaging |
| core.messaging.password                           | `"admin"`                   | Password to access the messaging |
| core.messaging.host                               | `"messaging-service"`       | Host where is the messaging located when using internal messaging. **Change only if you know what you are doing!** |
| core.messaging.amqp.port                          | `5672`                      | Port where Core waits for the internal messaging. **Change only if you know what you are doing!** |
| core.messaging.virtualHost                        | `"/"`                       | RabbitMQ virtual host, used when `global.messaging.virtualHost` is empty |
| core.messaging.timeQuality.enabled                | `false`                     | Enable Core's time-quality messaging integration (settable also via global.messaging.timeQuality.enabled) |
| core.workloadType                                 | `"Deployment"`              | Core workload type. Set to `"StatefulSet"` to get stable pod identities for per-instance proxy queues and serial-number instance ids. `StatefulSet` requires Kubernetes >= 1.28, which auto-stamps the `apps.kubernetes.io/pod-index` label used to derive the per-pod serial-number instance id (helm install fails on older clusters) |
| core.platformInstanceId                           | `""`                        | Explicit stable per-replica integer (0-65535) exported as `PLATFORM_INSTANCE_ID` for Core's serial number generator. Empty + `StatefulSet` auto-derives it from the pod ordinal (recommended for multi-replica signing); empty + multi-replica `Deployment` falls back to IP-derivation and risks duplicate serials. Setting it on any multi-replica workload is rejected (helm fails), since one shared value collides across replicas. |
| core.javaOpts                                     | `""`                        | Customize Java system properties |
| core.serviceAccount.create                        | `true`                      | Specifies whether a service account should be created |
| core.serviceAccount.annotations                   | `{}`                        | Annotations to add to the service account |
| core.serviceAccount.name                          | `"ilm-sa"`                  | The name of the service account to use. If not set and create is true, a name is generated using the fullname template |
| core.clustering.domain                            | `cluster.local`             | DNS domain of the Kubernetes cluster |

#### Customization parameters

| Parameter                     | Default value | Description |
|-------------------------------|---------------|-------------|
| core.initContainers           | `[]`          | Init containers |
| core.sidecarContainers        | `[]`          | Sidecar containers |
| core.additionalVolumes        | `[]`          | Additional volumes |
| core.additionalVolumeMounts   | `[]`          | Additional volume mounts |
| core.additionalPorts          | `[]`          | Additional ports |
| core.additionalEnv.variables  | `[]`          | Additional environment variables |
| core.additionalEnv.secrets    | `[]`          | Additional environment secrets |
| core.additionalEnv.configMaps | `[]`          | Additional environment config maps |

#### Values set in two places

A chart cannot read the values of another chart that it does not contain. These values of Core therefore repeat a value from another place. When you change one of them, set both. The chart refuses values that differ. It does not compare the values of an optional component that is disabled.

| Parameter                                          | Default value   | Must equal                                        |
|----------------------------------------------------|-----------------|---------------------------------------------------|
| core.nameOverride                                  | `platform-core` | `nameOverride`                                    |
| core.fullnameOverride                              | `""`            | `fullnameOverride`                                |
| core.platform.authService.port                     | `8080`          | `authService.service.port`                        |
| core.platform.authOpaPolicies.port                 | `8080`          | `authOpaPolicies.service.port`                    |
| core.platform.schedulerService.port                | `8080`          | `schedulerService.service.port`                   |
| core.platform.provisioningRabbitMq.port            | `8077`          | `provisioningRabbitMq.service.port`               |
| core.platform.provisioningRabbitMq.securityEnabled | `false`         | `provisioningRabbitMq.bootstrap.security.enabled` |
| core.platform.keycloakInternal.port                | `8080`          | `keycloakInternal.service.port`                   |

### Parameters for associated containers

**Open Policy Agent**

| Parameter                                             | Default value               | Description |
|-------------------------------------------------------|-----------------------------|-------------|
| core.opa.image.registry                               | `hub.omnitrustregistry.com` | Docker registry name for the image |
| core.opa.image.repository                             | `ilm`                       | Docker image repository name |
| core.opa.image.name                                   | `opa`                       | Docker image name |
| core.opa.image.tag                                    | `1.23.3-static`             | Docker image tag |
| core.opa.image.digest                                 | `""`                        | Docker image digest, will override tag if specified |
| core.opa.image.pullPolicy                             | `IfNotPresent`              | Image pull policy |
| core.opa.image.pullSecrets                            | `[]`                        | Array of secret names for image pull |
| core.opa.image.command                                | `[]`                        | Override the default command |
| core.opa.image.args                                   | `[]`                        | Override the default args |
| core.opa.image.securityContext.runAsNonRoot           | `true`                      | Run the container as non-root user |
| core.opa.image.securityContext.readOnlyRootFilesystem | `true`                      | Run the container with read-only root filesystem |
| core.opa.image.resources                              | `{}`                        | The resources for the container |

**cURL**

| Parameter                                              | Default value               | Description |
|--------------------------------------------------------|-----------------------------|-------------|
| core.curl.image.registry                               | `hub.omnitrustregistry.com` | Docker registry name for the image |
| core.curl.image.repository                             | `ilm`                       | Docker image repository name |
| core.curl.image.name                                   | `curl`                      | Docker image name |
| core.curl.image.tag                                    | `8.24.0`                    | Docker image tag |
| core.curl.image.digest                                 | `""`                        | Docker image digest, will override tag if specified |
| core.curl.image.pullPolicy                             | `IfNotPresent`              | Image pull policy |
| core.curl.image.pullSecrets                            | `[]`                        | Array of secret names for image pull |
| core.curl.image.command                                | `[]`                        | Override the default command |
| core.curl.image.args                                   | `[]`                        | Override the default args |
| core.curl.image.securityContext.runAsNonRoot           | `true`                      | Run the container as non-root user |
| core.curl.image.securityContext.readOnlyRootFilesystem | `true`                      | Run the container with read-only root filesystem |
| core.curl.image.resources                              | `{}`                        | The resources for the container |

**time-quality-monitor**

| Parameter                                                            | Default value               | Description |
|----------------------------------------------------------------------|-----------------------------|-------------|
| core.timeQualityMonitor.enabled                                      | `false`                     | Enable the time-quality-monitor sidecar container |
| core.timeQualityMonitor.image.registry                               | `hub.omnitrustregistry.com` | Docker registry name for the image |
| core.timeQualityMonitor.image.repository                             | `ilm-private`               | Docker image repository name |
| core.timeQualityMonitor.image.name                                   | `time-quality-monitor`      | Docker image name |
| core.timeQualityMonitor.image.tag                                    | `1.0.3`                     | Docker image tag |
| core.timeQualityMonitor.image.digest                                 | `""`                        | Docker image digest, will override tag if specified |
| core.timeQualityMonitor.image.pullPolicy                             | `IfNotPresent`              | Image pull policy |
| core.timeQualityMonitor.image.pullSecrets                            | `[]`                        | Array of secret names for image pull |
| core.timeQualityMonitor.image.command                                | `[]`                        | Override the default command |
| core.timeQualityMonitor.image.args                                   | `[]`                        | Override the default args |
| core.timeQualityMonitor.image.securityContext.runAsNonRoot           | `true`                      | Run the container as non-root user |
| core.timeQualityMonitor.image.securityContext.readOnlyRootFilesystem | `true`                      | Run the container with read-only root filesystem |
| core.timeQualityMonitor.image.resources                              | `{}`                        | The resources for the container |
| core.timeQualityMonitor.logging.level                                | `INFO`                      | Log level for the time-quality-monitor process |
| core.timeQualityMonitor.additionalEnv.variables                      | `[]`                        | Additional environment variables of the sidecar alone, see [The time-quality monitor sidecar](#the-time-quality-monitor-sidecar) |
| core.timeQualityMonitor.additionalEnv.secrets                        | `[]`                        | Additional environment secrets of the sidecar alone |
| core.timeQualityMonitor.additionalEnv.configMaps                     | `[]`                        | Additional environment config maps of the sidecar alone |

### Probes parameters

For mode details about probes, see the [Kubernetes documentation](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/).

| Parameter                                       | Default value | Description |
|-------------------------------------------------|---------------|-------------|
| core.image.probes.liveness.enabled              | `false`       | Enable/disable liveness probe |
| core.image.probes.liveness.custom               | `{}`          | Custom liveness probe command. When defined, it will override the default command |
| core.image.probes.liveness.initialDelaySeconds  | `60`          | Initial delay seconds for liveness probe |
| core.image.probes.liveness.timeoutSeconds       | `5`           | Timeout seconds for liveness probe |
| core.image.probes.liveness.periodSeconds        | `10`          | Period seconds for liveness probe |
| core.image.probes.liveness.successThreshold     | `1`           | Success threshold for liveness probe |
| core.image.probes.liveness.failureThreshold     | `3`           | Failure threshold for liveness probe |
| core.image.probes.readiness.enabled             | `true`        | Enable/disable readiness probe |
| core.image.probes.readiness.custom              | `{}`          | Custom readiness probe command. When defined, it will override the default command |
| core.image.probes.readiness.initialDelaySeconds | `15`          | Initial delay seconds for readiness probe |
| core.image.probes.readiness.timeoutSeconds      | `5`           | Timeout seconds for readiness probe |
| core.image.probes.readiness.periodSeconds       | `10`          | Period seconds for readiness probe |
| core.image.probes.readiness.successThreshold    | `1`           | Success threshold for readiness probe |
| core.image.probes.readiness.failureThreshold    | `3`           | Failure threshold for readiness probe |
| core.image.probes.startup.enabled               | `true`        | Enable/disable startup probe |
| core.image.probes.startup.custom                | `{}`          | Custom startup probe command. When defined, it will override the default command |
| core.image.probes.startup.initialDelaySeconds   | `15`          | Initial delay seconds for startup probe |
| core.image.probes.startup.timeoutSeconds        | `5`           | Timeout seconds for startup probe |
| core.image.probes.startup.periodSeconds         | `10`          | Period seconds for startup probe |
| core.image.probes.startup.successThreshold      | `1`           | Success threshold for startup probe |
| core.image.probes.startup.failureThreshold      | `180`         | Failure threshold for startup probe, in failed probes. With `periodSeconds` of `10`, leaves about 30 minutes for the database migrations Core runs at startup |

**Open Policy Agent**

| Parameter                                           | Default value | Description |
|-----------------------------------------------------|---------------|-------------|
| core.opa.image.probes.liveness.enabled              | `false`       | Enable/disable liveness probe |
| core.opa.image.probes.liveness.custom               | `{}`          | Custom liveness probe command. When defined, it will override the default command |
| core.opa.image.probes.liveness.initialDelaySeconds  | `5`           | Initial delay seconds for liveness probe |
| core.opa.image.probes.liveness.timeoutSeconds       | `5`           | Timeout seconds for liveness probe |
| core.opa.image.probes.liveness.periodSeconds        | `10`          | Period seconds for liveness probe |
| core.opa.image.probes.liveness.successThreshold     | `1`           | Success threshold for liveness probe |
| core.opa.image.probes.liveness.failureThreshold     | `3`           | Failure threshold for liveness probe |
| core.opa.image.probes.readiness.enabled             | `true`        | Enable/disable readiness probe |
| core.opa.image.probes.readiness.custom              | `{}`          | Custom readiness probe command. When defined, it will override the default command |
| core.opa.image.probes.readiness.initialDelaySeconds | `5`           | Initial delay seconds for readiness probe |
| core.opa.image.probes.readiness.timeoutSeconds      | `5`           | Timeout seconds for readiness probe |
| core.opa.image.probes.readiness.periodSeconds       | `10`          | Period seconds for readiness probe |
| core.opa.image.probes.readiness.successThreshold    | `1`           | Success threshold for readiness probe |
| core.opa.image.probes.readiness.failureThreshold    | `3`           | Failure threshold for readiness probe |
| core.opa.image.probes.startup.enabled               | `false`       | Enable/disable startup probe |
| core.opa.image.probes.startup.custom                | `{}`          | Custom startup probe command. When defined, it will override the default command |
| core.opa.image.probes.startup.initialDelaySeconds   | `5`           | Initial delay seconds for startup probe |
| core.opa.image.probes.startup.timeoutSeconds        | `5`           | Timeout seconds for startup probe |
| core.opa.image.probes.startup.periodSeconds         | `10`          | Period seconds for startup probe |
| core.opa.image.probes.startup.successThreshold      | `1`           | Success threshold for startup probe |
| core.opa.image.probes.startup.failureThreshold      | `3`           | Failure threshold for startup probe |

**Time Quality Monitor**

| Parameter                                                          | Default value | Description |
|--------------------------------------------------------------------|---------------|-------------|
| core.timeQualityMonitor.image.probes.liveness.enabled              | `true`        | Enable/disable liveness probe |
| core.timeQualityMonitor.image.probes.liveness.custom               | `{}`          | Custom liveness probe command. When defined, it will override the default command |
| core.timeQualityMonitor.image.probes.liveness.initialDelaySeconds  | `5`           | Initial delay seconds for liveness probe |
| core.timeQualityMonitor.image.probes.liveness.timeoutSeconds       | `5`           | Timeout seconds for liveness probe |
| core.timeQualityMonitor.image.probes.liveness.periodSeconds        | `10`          | Period seconds for liveness probe |
| core.timeQualityMonitor.image.probes.liveness.successThreshold     | `1`           | Success threshold for liveness probe |
| core.timeQualityMonitor.image.probes.liveness.failureThreshold     | `3`           | Failure threshold for liveness probe |
| core.timeQualityMonitor.image.probes.readiness.enabled             | `true`        | Enable/disable readiness probe |
| core.timeQualityMonitor.image.probes.readiness.custom              | `{}`          | Custom readiness probe command. When defined, it will override the default command |
| core.timeQualityMonitor.image.probes.readiness.initialDelaySeconds | `5`           | Initial delay seconds for readiness probe |
| core.timeQualityMonitor.image.probes.readiness.timeoutSeconds      | `5`           | Timeout seconds for readiness probe |
| core.timeQualityMonitor.image.probes.readiness.periodSeconds       | `10`          | Period seconds for readiness probe |
| core.timeQualityMonitor.image.probes.readiness.successThreshold    | `1`           | Success threshold for readiness probe |
| core.timeQualityMonitor.image.probes.readiness.failureThreshold    | `3`           | Failure threshold for readiness probe |
| core.timeQualityMonitor.image.probes.startup.enabled               | `false`       | Enable/disable startup probe |
| core.timeQualityMonitor.image.probes.startup.custom                | `{}`          | Custom startup probe command. When defined, it will override the default command |
| core.timeQualityMonitor.image.probes.startup.initialDelaySeconds   | `5`           | Initial delay seconds for startup probe |
| core.timeQualityMonitor.image.probes.startup.timeoutSeconds        | `5`           | Timeout seconds for startup probe |
| core.timeQualityMonitor.image.probes.startup.periodSeconds         | `10`          | Period seconds for startup probe |
| core.timeQualityMonitor.image.probes.startup.successThreshold      | `1`           | Success threshold for startup probe |
| core.timeQualityMonitor.image.probes.startup.failureThreshold      | `3`           | Failure threshold for startup probe |

## Platform parameters

The following values configure the parts of the platform that belong to no single component:

| Parameter                            | Default value                            | Description |
|--------------------------------------|------------------------------------------|-------------|
| nameOverride                         | `platform-core`                          | Override for the chart name. `core.nameOverride` must have the same value. Used as the `app.kubernetes.io/name` selector label value and as input to the `ilm.fullname` helper (which names the optional Ingress resource). Pinned to keep selectors and resource names stable across chart renames; changing this requires manual cleanup of existing Deployments and Ingresses. |
| fullnameOverride                     | `""`                                     | Override for the fully qualified app name. `core.fullnameOverride` must have the same value. |
| hostName                             | `ilm.local`                              | Hostname (FQDN) for the platform. Keycloak, Core and MCP do not read it, they need `global.hostName` |
| ingress.enabled                      | `false`                                  | Install ingress resource. Requires `global.apiGateway.enabled: true` |
| ingress.certificate.source           | `internal`                               | Source for the ingress TLS certificate: <ul> <li>`external` for certificate provided as secret defined in `ingress.tls.secretName`</li> <li>`internal` will generate internal CA and TLS certificate to be used</li> </ul> |
| ingress.class                        | `""`                                     | Name of the `IngressClass` of your Ingress controller. Required with `ingress.enabled: true` |
| ingress.annotations                  | `{}`                                     | Annotations for your Ingress controller, rendered as templates. One with an empty value is left out. See [Annotations for ingress-nginx](#annotations-for-ingress-nginx) |
| ingress.tls.secretName               | `ilm-ingress-tls`                        | Ingress TLS certificate and private key secret name |
| gatewayApi.enabled                   | `false`                                  | Creates an `HTTPRoute` for a Gateway of yours, see [HTTPRoute for the Gateway API](#httproute-for-the-gateway-api) |
| gatewayApi.parentRefs                | `[]`                                     | Gateways that the route attaches to, in the form of `spec.parentRefs` of an `HTTPRoute`. Required with `gatewayApi.enabled: true`. Without `sectionName` the route serves every listener of the Gateway that accepts it, also one for plain HTTP |
| gatewayApi.hostnames                 | `[]`                                     | Host names of the route. When it is empty, the route has `global.hostName`, or `hostName` when that is empty too |
| gatewayApi.timeouts.request          | `""`                                     | Limit for a whole request, for example `60s`. It also ends the event streams of the MCP server. When it is empty, the limit of your Gateway applies |
| nodeSelector                         | `{}`                                     | Labels of the nodes that the jobs may run on that register the administrator and the connectors. For the pods of a component, set the key under the key of that component, for example `core.nodeSelector` or `apiGateway.nodeSelector` |
| tolerations                          | `[]`                                     | Node taints that these jobs tolerate |
| affinity                             | `{}`                                     | Affinity rules of these jobs |
| registerConnectors                   | `true`                                   | Whether the connectors should be registered in the platform on install and upgrade. A registration that fails does not fail the release |
| commonCredentialProvider.enabled     | `true`                                   | Whether the Common Credential Provider should be enabled |
| pyAdcsConnector.enabled              | `false`                                  | Whether the PyADCS Connector should be enabled |
| hashicorpVaultConnector.enabled      | `false`                                  | Whether the HashiCorp Vault Connector should be enabled |
| x509ComplianceProvider.enabled       | `false`                                  | Whether the X.509 Compliance Provider should be enabled |
| cryptosenseDiscoveryProvider.enabled | `false`                                  | Whether the Cryptosense Discovery Provider should be enabled |
| ctLogsDiscoveryProvider.enabled      | `false`                                  | Whether the CT Logs Discovery Provider should be enabled |
| networkDiscoveryProvider.enabled     | `false`                                  | Whether the Network Discovery Provider should be enabled |
| keystoreEntityProvider.enabled       | `false`                                  | Whether the Keystore Entity Provider should be enabled |
| softwareCryptographyProvider.enabled | `false`                                  | Whether the Software Cryptography Provider should be enabled |
| emailNotificationProvider.enabled    | `false`                                  | Whether the Email Notification Provider should be enabled |
| webhookNotificationProvider.enabled  | `false`                                  | Whether the Webhook Notification Provider should be enabled |
| timestampFormattingConnector.enabled | `false`                                  | Whether the Timestamp Formatting Connector should be enabled |

**kubectl**

| Parameter                                            | Default value               | Description |
|------------------------------------------------------|-----------------------------|-------------|
| kubectl.image.registry                               | `hub.omnitrustregistry.com` | Docker registry name for the image |
| kubectl.image.repository                             | `ilm`                       | Docker image repository name |
| kubectl.image.name                                   | `kubectl`                   | Docker image name |
| kubectl.image.tag                                    | `1.38.0-1`                  | Docker image tag |
| kubectl.image.digest                                 | `""`                        | Docker image digest, will override tag if specified |
| kubectl.image.pullPolicy                             | `IfNotPresent`              | Image pull policy |
| kubectl.image.pullSecrets                            | `[]`                        | Array of secret names for image pull |
| kubectl.image.command                                | `[]`                        | Override the default command |
| kubectl.image.args                                   | `[]`                        | Override the default args |
| kubectl.image.securityContext.runAsNonRoot           | `true`                      | Run the container as non-root user |
| kubectl.image.securityContext.readOnlyRootFilesystem | `true`                      | Run the container with read-only root filesystem |

### HTTPRoute for the Gateway API

With `gatewayApi.enabled: true` the chart creates an `HTTPRoute`. It needs a controller and the resource definitions of the Gateway API in the cluster, and a `Gateway` of yours that accepts routes from the namespace of the platform:

```yaml
gatewayApi:
  enabled: true
  parentRefs:
    - name: my-gateway
      namespace: gateways
      sectionName: https
```

- With the API gateway, the route sends everything to it. With `global.apiGateway.enabled: false`, it sends each public path to its service, for the components that are on. The paths are then the ones of [Public Routes](https://docs.otilm.com/docs/certificate-key/installation-guide/deployment/routes); changes in `apiGateway.backend` do not apply. Your controller must then support `URLRewrite` filters and matches on the method, which are optional features of the Gateway API.
- TLS, its certificate and a redirect from HTTP belong to your `Gateway`. The chart creates none of them.
- **Your `Gateway` must remove the client certificate header (`global.auth.header.certificate`, by default `ssl-client-cert`) that a caller sends, and set it only from the TLS handshake.** The route, or the API gateway when it is on, removes it only on the paths of the MCP server. A filter on the other paths would also remove the header that your `Gateway` sets.

### Annotations for ingress-nginx

These annotations ask for the client certificate and pass it on to the gateway. With `ingress.class: nginx` the chart requires each of them; an empty text leaves one out:

```yaml
ingress:
  enabled: true
  class: nginx
  annotations:
    nginx.ingress.kubernetes.io/backend-protocol: "HTTP"
    nginx.ingress.kubernetes.io/auth-tls-verify-client: "optional"
    nginx.ingress.kubernetes.io/auth-tls-secret: "{{ .Release.Namespace }}/trusted-certificates"
    nginx.ingress.kubernetes.io/auth-tls-verify-depth: "3"
    nginx.ingress.kubernetes.io/auth-tls-pass-certificate-to-upstream: "true"
    nginx.ingress.kubernetes.io/proxy-buffer-size: "256k"
```

## MCP server parameters

The chart installs the [MCP server chart](https://github.com/OmniTrustILM/mcp-server/blob/main/deploy/charts/mcp-server/README.md) as its dependency `mcpServer`, whose README describes all of its values. MCP needs ILM 2.21.0 or later and `global.hostName`: the MCP chart does not see this chart's top-level `hostName`. In `managed` mode the bundled Keycloak must run an image built with the features `token-exchange-delegation`, `parameterized-scopes` and, unless `global.mcp.cimd.enabled` is `false`, `cimd`; `start --optimized` does not add a feature the image lacks.

The README's section [Umbrella mode](https://github.com/OmniTrustILM/mcp-server/blob/main/deploy/charts/mcp-server/README.md#umbrella-mode) describes both identity modes, [docs/keycloak](https://github.com/OmniTrustILM/mcp-server/tree/main/docs/keycloak) the Keycloak objects and clients, and [Shared HTTP authentication](https://github.com/OmniTrustILM/mcp-server/blob/main/docs/shared-http-authentication.md) what an external provider must offer. [MCP on an existing installation](./upgrading.md#mcp-on-an-existing-installation) describes the operations on an installation that runs already.

| Parameter                               | Default value   | Description                                                                                                     |
|-----------------------------------------|-----------------|-----------------------------------------------------------------------------------------------------------------|
| mcpServer.access                        | `read-only`     | The tools MCP offers: `read-only`, `read-write` or `full`                                                       |
| mcpServer.networkPolicy.enabled         | `false`         | Renders MCP's NetworkPolicy, which admits the API gateway and lets MCP reach DNS, Core and the bundled Keycloak. With `global.apiGateway.enabled: false`, set `mcpServer.networkPolicy.ingress` to the pods of your edge |
| mcpServer.security.issuer               | `""`            | External mode, required: the issuer of the provider's tokens                                                    |
| mcpServer.security.jwkSetUri            | `""`            | External mode, required: the provider's key set                                                                 |
| mcpServer.security.tokenUri             | `""`            | External mode, required: the provider's token endpoint                                                          |
| mcpServer.security.clientId             | `""`            | External mode, required: MCP's client at the provider                                                           |
| mcpServer.security.clientSecretRef.name | `""`            | External mode: an existing Secret that holds that client's secret; required unless `global.mcp.clientSecret` is set |
| mcpServer.security.clientSecretRef.key  | `client-secret` | External mode: the key of the client secret in that Secret                                                      |
| mcpServer.security.exchangeMode         | `""`            | External mode, required: `standard` or `delegation`                                                             |
| mcpServer.security.exchangeScope        | `""`            | External mode: the scopes MCP requests in the exchange; empty uses the provider's defaults                      |
| mcpServer.security.authorizationScopes  | `[]`            | External mode: further scopes MCP advertises to clients for sign-in                                             |
| mcpServer.security.requiredScope        | `mcp:access`    | The scope a user's token must carry                                                                             |
| mcpServer.security.apiAudience          | `ilm`           | The audience of the exchanged token, which ILM accepts                                                          |

## Azure Service Bus

To connect Core and the scheduler to an Azure Service Bus namespace, turn on external messaging with `global.messaging.external.enabled: true` and turn off the bundled RabbitMQ with `messagingService.enabled: false`, then set `global.messaging.external.brokerType` to `servicebus`, `global.messaging.external.host` to the namespace host (`<namespace>.servicebus.windows.net`) and `global.messaging.external.amqp.port` to `5671`. Both Service Bus settings are read from global values only, so that Core and the scheduler always agree; the chart refuses them under `core.messaging.external` and `schedulerService.messaging.external`, takes the namespace host and port from `global.messaging.external` only, and refuses `servicebus` or `entraId` unless `global.messaging.external.enabled` is `true`. The chart then sets `BROKER_TYPE` to `SERVICEBUS` and `BROKER_URL` to `amqps://<host>:<port>` on both. A variable of the same name in `core.additionalEnv.variables` or `schedulerService.additionalEnv.variables` takes precedence, for example a `BROKER_URL` with connection options of your own; one supplied through the `secrets` or `configMaps` beside them does not. Service Bus closes a connection when the Entra ID token it was opened with expires. Core and the scheduler recover, but with an image before platform 2.21.0 the sends and receives on the closed connection fail first; a `BROKER_URL` in `failover:(...)` form for both, for example once in `global.additionalEnv.variables`, avoids those failures. From 2.21.0 they use failover on their own. Token expiry, reconnects and the connection options are described in [Azure Service Bus messaging](https://docs.otilm.com/docs/certificate-key/installation-guide/deployment/messaging/azure-service-bus#connection-and-token-expiry). With `core.timeQualityMonitor.enabled`, its sidecar gets the same type and the plain URL, never a `BROKER_URL` from `global.additionalEnv` or `core.additionalEnv`, and authenticates as `global.messaging.external.authentication` says, like Core ([below](#the-time-quality-monitor-sidecar)). The bundled provisioning service (`global.provisioning.rabbitMq.enabled`) works only with RabbitMQ.

`global.messaging.external.authentication` selects how Core, the scheduler and the time-quality monitor authenticate to the namespace:

- `credentials`, the default: with a shared access policy. Set its name as `global.messaging.username` and `global.messaging.coreUsername` and its key as `global.messaging.password` and `global.messaging.corePassword`, or supply them in `global.messaging.existingSecret`.
- `entraId`: with Microsoft Entra ID. The chart then requires no messaging username or password for Core and the scheduler and passes none to them; any that are set are ignored. Set the identity on Core and the scheduler with `BROKER_AZURE_TENANT_ID`, `BROKER_AZURE_CLIENT_ID` and `BROKER_AZURE_CLIENT_SECRET`, through `core.additionalEnv.variables` and `schedulerService.additionalEnv.variables`, and reference the client secret from a Secret with `valueFrom.secretKeyRef`. `global.additionalEnv` would reach every component's pods, so keep a client secret out of it.

### The time-quality monitor sidecar

With `credentials`, the sidecar connects with its own shared access policy, `global.messaging.timeQualityMonitorUsername` and `global.messaging.timeQualityMonitorPassword`. With `entraId` it authenticates with Entra ID too: the chart requires neither value, writes neither into the messaging Secret and passes the sidecar no broker username or password, also with `global.messaging.existingSecret`. Give it its own Entra ID settings in `core.timeQualityMonitor.additionalEnv`; the chart refuses an enabled sidecar under `entraId` whose `core.timeQualityMonitor.additionalEnv` is empty. Neither `global.additionalEnv` nor `core.additionalEnv` reaches the sidecar. It reads the same `BROKER_AZURE_*` variables as Core:

- **Client secret:** `BROKER_AZURE_TENANT_ID` and `BROKER_AZURE_CLIENT_ID`, and `BROKER_AZURE_CLIENT_SECRET` with `valueFrom.secretKeyRef`, in `core.timeQualityMonitor.additionalEnv.variables`.
- **Workload identity:** `BROKER_AZURE_CREDENTIAL_TYPE: workload-identity`. With Core's pod labeled through `core.podLabels` and its service account annotated through `core.serviceAccount.annotations` for workload identity, the sidecar authenticates as Core's identity. Set this type even where Core uses `managed-identity`: the monitor's managed identity credential does not use the federated token that workload identity provides.
- **Managed identity:** `BROKER_AZURE_CREDENTIAL_TYPE: managed-identity`, with `BROKER_AZURE_CLIENT_ID` for a user-assigned identity, on a pod without workload identity.

Workload and managed identity need time-quality monitor 1.0.3 or later, the chart's default image, which reads `BROKER_AZURE_CREDENTIAL_TYPE`. A client secret also works with earlier 1.0.x images. A variable in `core.timeQualityMonitor.additionalEnv.variables` takes precedence over one the chart renders for the sidecar; one from `core.timeQualityMonitor.additionalEnv.secrets` or `configMaps` does not. Leave `LISTEN_PORT` unset: the probes call the monitor on port 8082.

Core sends the monitor its configuration only with `core.messaging.timeQuality.enabled`, so the example sets both:

```yaml
core:
  messaging:
    timeQuality:
      enabled: true
  timeQualityMonitor:
    enabled: true
    additionalEnv:
      variables:
        - name: BROKER_AZURE_CREDENTIAL_TYPE
          value: workload-identity
```

A sidecar that cannot authenticate when it starts never becomes ready, and neither does Core's pod. When a later reconnect fails, the sidecar reports `DEGRADED` on its health endpoint and stays ready through its few redials, `RETRIES` of them on the `BACKOFF` schedule; if they all fail it exits and restarts, and Core's pod is not ready until it connects again. Both can be raised in `core.timeQualityMonitor.additionalEnv.variables`.

## Additional parameters

Additional parameters may be found in the respective `values.yaml` and dependencies.
See dependent charts for the description of available parameters.

## Existing credential bundles

| Parameter | Default | Required keys / behavior |
| --- | --- | --- |
| `core.database.existingSecret` | `""` | Core: `jdbcUsername`, `jdbcPassword` |
| `authService.database.existingSecret` | `""` | Complete `connection-string` |
| `pgBouncer.database.existingSecret` | `""` | Complete `userlist.txt`; keep nonsecret `auth_user` username configured |
| `keycloakInternal.existingSecret` | `""` | `username`, `password`, `database_host`, `database_port`, `database_name`, `database_user`, `database_password`; endpoint keys must match the effective JDBC values, including pgBouncer host/port when enabled |
| `keycloakInternal.realmImport.existingSecret` | `""` | Complete realm JSON, used without Helm template expansion |
| `keycloakInternal.realmImport.key` | `ilm_realm.json` | Key mapped to fixed import file `ilm_realm.json` |
| `global.keycloak.clientSecretRef` | `{}` | Client Secret reference for automatic internal-provider registration, with required `name` and `key` |
| `global.mcp.clientSecretRef` | `{}` | Managed MCP: Secret reference for the client secret of `ilm-mcp`, with required `name` and `key`, instead of `global.mcp.clientSecret`; requires `keycloakInternal.realmImport.existingSecret` and a name other than `mcp-server-secret` |
| `schedulerService.existingSecret` | `""` | `dbUsername`, `dbPassword` |
| `emailNotificationProvider.existingSecret` | `""` | `dbUsername`, `dbPassword`, `smtpUsername`, `smtpPassword` |
| `webhookNotificationProvider.existingSecret` | `""` | `dbUsername`, `dbPassword` |
| `commonCredentialProvider.existingSecret` | `""` | `username`, `password` |
| `keystoreEntityProvider.existingSecret` | `""` | `username`, `password` |
| `networkDiscoveryProvider.existingSecret` | `""` | `username`, `password` |
| `softwareCryptographyProvider.existingSecret` | `""` | `username`, `password` |
| `ctLogsDiscoveryProvider.existingSecret` | `""` | `database_host`, `database_port`, `database_name`, `database_user`, `database_password` |
| `hashicorpVaultConnector.existingSecret` | `""` | `database_host`, `database_port`, `database_name`, `database_user`, `database_password` |
| `externalAuthorityProvider.existingSecret` | `""` | `username`, `password` |
| `pyAdcsConnector.existingSecret` | `""` | `database_host`, `database_port`, `database_name`, `database_user`, `database_password` |
| `otpkiConnector.existingSecret` | `""` | `login_password_key`; works with an empty inline HMAC key |
| `global.messaging.existingSecret` | `""` | Shared messaging bundle, ahead of a chart's own bundle, such as `core.messaging.existingSecret` |
| `core.messaging.existingSecret` | `""` | Core-local messaging bundle name |
| `core.registerInternalKeycloak` | `true` | Register the internal provider when Keycloak is enabled; false skips automatic provider registration and leaves existing provider settings unchanged |

References select namespace-local Secrets and suppress only their matching generated credential resources and credential-derived checksums. Empty options retain legacy behavior. Each database component retains its own key format. Keep noncredential database URLs/schema/SSL configuration unchanged. Prepare the complete referenced bundles before synchronizing workloads; charts do not look up Secret data or automatically roll out on external Secret changes.

The shared messaging bundle preserves `messaging.username`, `messaging.password`, `messaging.core.username`, `messaging.core.password`, `messaging.provisioner.username`, `messaging.provisioner.password`, `messaging.proxy.username`, `messaging.proxy.password`, `messaging.cookie` and complete `messaging.definitions.json`. When the time-quality monitor is enabled with `credentials` authentication, also supply `messaging.time-quality-monitor.username` and `messaging.time-quality-monitor.password`. Existing external-broker configurations keep their current subset of applicable keys. With `global.messaging.external.authentication: entraId`, Core, the scheduler and the time-quality monitor read no messaging username or password, so the bundle can leave out `messaging.username`, `messaging.password`, `messaging.core.username`, `messaging.core.password`, `messaging.time-quality-monitor.username` and `messaging.time-quality-monitor.password`.

For adoption without registration reruns, select `registerConnectors: false`, `core.registerAdmin.enabled: false` and `core.registerInternalKeycloak: false` explicitly. Their defaults remain unchanged. Secret-backed realm import preserves the schema script and maps unchanged JSON to a read-only subPath; restart the workload to receive file changes. Core's `INTERNAL_OAUTH_SECRET` is a provider-registration input and is omitted when that registration is disabled; runtime OAuth uses the existing stored provider settings.

Use `global.messaging.existingSecret` for the umbrella shared bundle. A Core-local `core.messaging.existingSecret` alone is rejected while `global.config.enabled` is true, because sibling charts also consume the shared bundle. The local Core name is available with global sharing disabled.

A Core `global.keycloak.clientSecretRef` also requires `keycloakInternal.realmImport.existingSecret` while the internal Keycloak chart is rendered. Prepare the complete realm JSON with the same client credential; this avoids a separate inline realm secret. All shared messaging consumers require the global bundle name when `global.config.enabled` is true. Pin the desired chart package version explicitly; packaging counters are SemVer prerelease identifiers.
