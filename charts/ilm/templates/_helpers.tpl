{{/*
Expand the name of the chart.
*/}}
{{- define "ilm.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this (by the DNS naming spec).
If release name contains chart name it will be used as a full name.
*/}}
{{- define "ilm.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "ilm.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "ilm.labels" -}}
helm.sh/chart: {{ include "ilm.chart" . }}
{{ include "ilm.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Selector labels
*/}}
{{- define "ilm.selectorLabels" -}}
app.kubernetes.io/name: {{ include "ilm.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Create the name of the service account to use
*/}}
{{- define "ilm.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "ilm.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{/*
Non-empty when the register-admin hook renders. Gates the hook, its ServiceAccount, Role and RoleBinding.
*/}}
{{- define "ilm.registerAdmin.hook" -}}
{{- if and .Values.registerAdmin.enabled (eq .Values.registerAdmin.source "generated") }}true{{ end }}
{{- end }}

{{/*
The register-admin hook calls the Kubernetes API, so it runs under its own account. Core's account
(ilm.serviceAccountName, which carries serviceAccount.annotations) gets none of the hook's rights.
*/}}
{{- define "ilm.registerAdmin.serviceAccountName" -}}
ilm-register-admin-sa
{{- end }}

{{/*
Resolve the effective Core workload type, applying the default once.
Consumed by core-deployment.yaml and NOTES.txt so the default lives in a single place.
*/}}
{{- define "ilm.workloadType" -}}
{{- .Values.workloadType | default "Deployment" -}}
{{- end -}}

{{/*
Resolve the effective replica count (global overrides local). Single source of truth consumed
by core-deployment.yaml and ilm.core.multiReplica so the order lives in one place.
*/}}
{{- define "ilm.core.effectiveReplicaCount" -}}
{{- include "chart-lib.util.replicaCount" (dict "parts" (list .Values.global.replicaCount .Values.replicaCount)) -}}
{{- end -}}

{{/*
Whether Core is configured for multiple replicas (effective replicaCount > 1, or autoscaling
enabled with maxReplicas > 1). Returns "true" or "". Consumed by core-deployment.yaml and
NOTES.txt so the rule lives in one place.
*/}}
{{- define "ilm.core.multiReplica" -}}
{{- $replicaCount := include "ilm.core.effectiveReplicaCount" . -}}
{{- $autoscalingEnabled := .Values.autoscaling.enabled -}}
{{- $maxReplicas := .Values.autoscaling.maxReplicas -}}
{{- if or (gt (int $replicaCount) 1) (and $autoscalingEnabled (gt (int $maxReplicas) 1)) -}}true{{- end -}}
{{- end -}}

{{/*
Validate autoscaling configuration. Call once from any template that processes autoscaling.
*/}}
{{- define "ilm.core.validateAutoscaling" -}}
{{- if and .Values.autoscaling.enabled (lt (int .Values.autoscaling.maxReplicas) 1) -}}
{{- fail (printf "autoscaling.maxReplicas must be a positive integer, got: %v" .Values.autoscaling.maxReplicas) -}}
{{- end -}}
{{- end -}}

{{- define "ilm.registerConnectors" -}}
{{- if .Values.commonCredentialProvider.enabled }}
registerConnectors: true
{{- end}}
{{- end}}

{{/*
Return the image name
*/}}
{{- define "ilm.image" -}}
{{ include "chart-lib.images.image" (dict "image" .Values.image "global" .Values.global) }}
{{- end -}}

{{/*
Return the image name of the OPA
*/}}
{{- define "ilm.opa.image" -}}
{{ include "chart-lib.images.image" (dict "image" .Values.opa.image "global" .Values.global) }}
{{- end -}}

{{/*
Return the image name of the curl
*/}}
{{- define "ilm.curl.image" -}}
{{ include "chart-lib.images.image" (dict "image" .Values.curl.image "global" .Values.global) }}
{{- end -}}

{{/*
Return the image name of the kubectl
*/}}
{{- define "ilm.kubectl.image" -}}
{{ include "chart-lib.images.image" (dict "image" .Values.kubectl.image "global" .Values.global) }}
{{- end -}}

{{/*
Return the image pull secret names
*/}}
{{- define "ilm.imagePullSecrets" -}}
{{- $images := list .Values.image .Values.opa.image .Values.curl.image .Values.kubectl.image }}
{{- if .Values.timeQualityMonitor }}
{{- $images = append $images .Values.timeQualityMonitor.image }}
{{- end }}
{{ include "chart-lib.images.pullSecrets" (dict "images" $images "global" .Values.global) }}
{{- end -}}

{{/*
Return the ephemeral volume configuration
*/}}
{{- define "ilm.ephemeralVolume" -}}
{{ include "chart-lib.volumes.ephemeral" (dict "volumes" .Values.volumes "global" .Values.global.volumes) }}
{{- end -}}

{{/*
Render init containers, if any
*/}}
{{- define "ilm.customization.initContainers" -}}
{{- include "chart-lib.customizations.render.yaml" ( dict "parts" (list .Values.global.initContainers .Values.initContainers) "context" $ ) }}
{{- end -}}

{{/*
Render sidecar containers, if any
*/}}
{{- define "ilm.customization.sidecarContainers" -}}
{{- include "chart-lib.customizations.render.yaml" ( dict "parts" (list .Values.global.sidecarContainers .Values.sidecarContainers) "context" $ ) }}
{{- end -}}

{{/*
Render additional volumes, if any
*/}}
{{- define "ilm.customization.volumes" -}}
{{- include "chart-lib.customizations.render.yaml" ( dict "parts" (list .Values.global.additionalVolumes .Values.additionalVolumes) "context" $ ) }}
{{- end -}}

{{/*
Render additional volume mounts, if any
*/}}
{{- define "ilm.customization.volumeMounts" -}}
{{- include "chart-lib.customizations.render.yaml" ( dict "parts" (list .Values.global.additionalVolumeMounts .Values.additionalVolumeMounts) "context" $ ) }}
{{- end -}}

{{/*
Render customized ports, if any
*/}}
{{- define "ilm.customization.ports" -}}
{{- include "chart-lib.customizations.render.yaml" ( dict "parts" (list .Values.global.additionalPorts .Values.additionalPorts) "context" $ ) }}
{{- end -}}

{{/*
Render customized environment variables, if any
*/}}
{{- define "ilm.customization.env" -}}
{{- include "chart-lib.customizations.render.yaml" ( dict "parts" (list .Values.global.additionalEnv.variables .Values.additionalEnv.variables) "context" $ ) }}
{{- end -}}

{{/*
Render customized environment variables from configmaps and secrets, if any
*/}}
{{- define "ilm.customization.envFrom" -}}
{{- include "chart-lib.customizations.render.configMapEnv" ( dict "parts" (list .Values.global.additionalEnv.configMaps .Values.additionalEnv.configMaps) "context" $ ) }}
{{- include "chart-lib.customizations.render.secretEnv" ( dict "parts" (list .Values.global.additionalEnv.secrets .Values.additionalEnv.secrets) "context" $ ) }}
{{- end -}}

{{/*
Render customized command and arguments, if any
*/}}
{{- define "ilm.image.command" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.image.command "context" $) }}
{{- end -}}

{{- define "ilm.image.args" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.image.args "context" $) }}
{{- end -}}

{{- define "ilm.curl.image.command" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.curl.image.command "context" $) }}
{{- end -}}

{{- define "ilm.curl.image.args" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.curl.image.args "context" $) }}
{{- end -}}

{{- define "ilm.kubectl.image.command" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.kubectl.image.command "context" $) }}
{{- end -}}

{{- define "ilm.kubectl.image.args" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.kubectl.image.args "context" $) }}
{{- end -}}

{{- define "ilm.opa.image.command" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.opa.image.command "context" $) }}
{{- end -}}

{{- define "ilm.opa.image.args" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.opa.image.args "context" $) }}
{{- end -}}

{{/*
Return the image name of the time-quality-monitor
*/}}
{{- define "ilm.timeQualityMonitor.image" -}}
{{ include "chart-lib.images.image" (dict "image" .Values.timeQualityMonitor.image "global" .Values.global) }}
{{- end -}}

{{- define "ilm.timeQualityMonitor.image.command" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.timeQualityMonitor.image.command "context" $) }}
{{- end -}}

{{- define "ilm.timeQualityMonitor.image.args" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.timeQualityMonitor.image.args "context" $) }}
{{- end -}}

{{/*
Return true when the umbrella chart should use the in-cluster provisioning
RabbitMQ subchart instead of an externally configured provisioning API.
*/}}
{{- define "ilm.provisioning.useLocalSubchart" -}}
{{- if and (not .Values.global.provisioning.apiUrl) .Values.provisioningRabbitMq.enabled -}}true{{- end -}}
{{- end -}}

{{/*
Init container for provisioning the per-instance queue.
Rendered when proxy support is enabled and either the in-cluster bootstrap
service or an external provisioning API is configured.
Calls POST /api/v1/queues on the provisioning API. The JSON body is built
from global.provisioning.queue.* values inside a quoted heredoc, so the
shell never expands characters coming from values; only the literal
${HOSTNAME} token is substituted with the pod name. Transient transport
failures and transient statuses (408, 429, 5xx) are retried; permanent
transport failures (curl exit 1 unsupported protocol, 3 malformed URL, 60
TLS verification failure) and other 4xx responses print a diagnostic and
fail the init container immediately.
*/}}
{{- define "ilm.initContainer.provisionQueue" -}}
{{- $localProvisioningApi := eq (include "ilm.provisioning.useLocalSubchart" .) "true" }}
{{- if and .Values.global.proxy.enabled (or .Values.provisioningRabbitMq.enabled .Values.global.provisioning.apiUrl) }}
{{- $q := .Values.global.provisioning.queue | default dict }}
{{- if not (kindIs "map" $q) }}
{{- fail "global.provisioning.queue must be a map" }}
{{- end }}
{{- if not (and (kindIs "string" $q.exchange) $q.exchange) }}
{{- fail "global.provisioning.queue.exchange must be a non-empty string" }}
{{- end }}
{{- if not (and (kindIs "string" $q.routingKey) $q.routingKey) }}
{{- fail "global.provisioning.queue.routingKey must be a non-empty string" }}
{{- end }}
{{- if and (hasKey $q "properties") (not (kindIs "slice" $q.properties)) (not (kindIs "invalid" $q.properties)) }}
{{- fail "global.provisioning.queue.properties must be a list of name/value entries" }}
{{- end }}
{{- $props := dict }}
{{- range $i, $p := $q.properties }}
{{- if not (kindIs "map" $p) }}
{{- fail (printf "global.provisioning.queue.properties[%d] must be a map with name and value keys" $i) }}
{{- end }}
{{- if not (and (kindIs "string" $p.name) $p.name) }}
{{- fail (printf "global.provisioning.queue.properties[%d].name must be a non-empty string" $i) }}
{{- end }}
{{- if not (hasKey $p "value") }}
{{- fail (printf "global.provisioning.queue.properties[%d] (%s) must have a value key" $i $p.name) }}
{{- end }}
{{- if hasKey $props $p.name }}
{{- fail (printf "global.provisioning.queue.properties[%d] repeats name %q; each argument may be given once" $i $p.name) }}
{{- end }}
{{- $_ := set $props $p.name $p.value }}
{{- end }}
{{- if and $localProvisioningApi (ne $q.exchange .Values.provisioningRabbitMq.bootstrap.proxy.exchange) }}
{{- fail (printf "global.provisioning.queue.exchange (%q) must match provisioningRabbitMq.bootstrap.proxy.exchange (%q) when the in-cluster provisioning service is used" $q.exchange .Values.provisioningRabbitMq.bootstrap.proxy.exchange) }}
{{- end }}
- name: provision-instance-queue
  image: {{ include "ilm.curl.image" . }}
  imagePullPolicy: {{ .Values.curl.image.pullPolicy }}
  {{- if .Values.curl.image.securityContext }}
  securityContext: {{- .Values.curl.image.securityContext | toYaml | nindent 4 }}
  {{- end }}
  {{- if .Values.curl.image.resources }}
  resources: {{- toYaml .Values.curl.image.resources | nindent 4 }}
  {{- end }}
  env:
    - name: PROVISIONING_API_URL
      {{- if .Values.global.provisioning.apiUrl }}
      value: {{ .Values.global.provisioning.apiUrl | quote }}
      {{- else }}
      value: {{ printf "http://provisioning-rabbitmq-service:%s" (toString .Values.provisioningRabbitMq.service.port) | quote }}
      {{- end }}
    {{- if and $localProvisioningApi .Values.provisioningRabbitMq.bootstrap.security.enabled }}
    - name: PROVISIONING_API_KEY
      valueFrom:
        secretKeyRef:
          name: provisioning-rabbitmq-secret
          key: securityApiKey
    {{- else if and (not $localProvisioningApi) .Values.global.provisioning.apiKey }}
    - name: PROVISIONING_API_KEY
      valueFrom:
        secretKeyRef:
          name: provisioning-secret
          key: provisioningApiKey
    {{- end }}
  command:
    - /bin/sh
    - -c
    - |
      HOSTNAME=$(hostname)
      BODY=$(cat <<'EOF'
      {
        "name": "${HOSTNAME}",
        "exchange": {{ $q.exchange | toJson }},
        "routingKey": {{ $q.routingKey | toJson }},
        "properties": {{ $props | toJson }}
      }
      EOF
      )
      BODY=$(printf '%s' "$BODY" | sed "s/\${HOSTNAME}/${HOSTNAME}/g")
      while true; do
        if [ -n "${PROVISIONING_API_KEY:-}" ]; then
          OUT=$(curl -sS --connect-timeout 5 --max-time 30 -w '\n%{http_code}' -X POST "${PROVISIONING_API_URL}/api/v1/queues" \
            -H "Content-Type: application/json" \
            -H "X-API-Key: ${PROVISIONING_API_KEY}" \
            -d "${BODY}")
          RC=$?
        else
          OUT=$(curl -sS --connect-timeout 5 --max-time 30 -w '\n%{http_code}' -X POST "${PROVISIONING_API_URL}/api/v1/queues" \
            -H "Content-Type: application/json" \
            -d "${BODY}")
          RC=$?
        fi
        if [ "$RC" -ne 0 ]; then
          case "$RC" in
            1|3|60)
              echo "Provisioning request to ${PROVISIONING_API_URL} failed permanently (curl exit ${RC}), not retrying"
              exit 1
              ;;
            *)
              echo "Provisioning request to ${PROVISIONING_API_URL} failed (curl exit ${RC}), retrying in 5s..."
              sleep 5
              continue
              ;;
          esac
        fi
        CODE=$(printf '%s' "$OUT" | tail -n 1)
        RESPONSE=$(printf '%s' "$OUT" | sed '$d')
        case "$CODE" in
          2??)
            echo "Instance queue provisioned for ${HOSTNAME}"
            exit 0
            ;;
          408|429|5??)
            echo "Provisioning API at ${PROVISIONING_API_URL} not ready (HTTP ${CODE}), retrying in 5s..."
            sleep 5
            ;;
          *)
            echo "Queue provisioning failed (HTTP ${CODE}): ${RESPONSE}"
            exit 1
            ;;
        esac
      done
{{- end }}
{{- end -}}

{{/* Keep provider registration independent from enabled OAuth and admin registration. */}}
{{- define "ilm.registerInternalKeycloak" -}}
{{- $enabled := true -}}
{{- if hasKey .Values "registerInternalKeycloak" -}}
{{- if not (kindIs "bool" .Values.registerInternalKeycloak) -}}
{{- fail "registerInternalKeycloak must be a boolean" -}}
{{- end -}}
{{- $enabled = .Values.registerInternalKeycloak -}}
{{- end -}}
{{- if and .Values.global.keycloak.enabled $enabled -}}true{{- end -}}
{{- end -}}

{{/* Preserve generated-name rules unless a global or local existing bundle is selected. */}}
{{- define "ilm.messagingSecretName" -}}
{{- if and .Values.messaging.existingSecret (not .Values.global.messaging.existingSecret) .Values.global.config.enabled -}}
{{- fail "Use global.messaging.existingSecret for the ILM shared messaging bundle" -}}
{{- end -}}
{{- $existing := pluck "existingSecret" .Values.global.messaging .Values.messaging | compact | first -}}
{{- if $existing -}}
{{- $existing -}}
{{- else -}}
messaging-secret
{{- end -}}
{{- end -}}

{{/*
The dialect of an external broker: "rabbitmq" (the default) or "servicebus". The bundled broker is RabbitMQ. The broker
type and the authentication are read from global values only, as the scheduler subchart sees only those, and for the
same reason Service Bus needs the global external switch rather than Core's own.
*/}}
{{- define "ilm.messaging.brokerType" -}}
{{- range $key := list "brokerType" "authentication" -}}
{{- if dig "messaging" "external" $key "" $.Values.schedulerService -}}
{{- fail (printf "Set global.messaging.external.%s instead of schedulerService.messaging.external.%s, so that Core and the scheduler agree" $key $key) -}}
{{- end -}}
{{- if dig "external" $key "" $.Values.messaging -}}
{{- fail (printf "Set global.messaging.external.%s instead of messaging.external.%s, so that Core and the scheduler agree" $key $key) -}}
{{- end -}}
{{- end -}}
{{- $type := .Values.global.messaging.external.brokerType | default "" -}}
{{- $authentication := .Values.global.messaging.external.authentication | default "" -}}
{{- if not (has $type (list "" "rabbitmq" "servicebus")) -}}
{{- fail (printf "global.messaging.external.brokerType must be rabbitmq or servicebus, got: %s" $type) -}}
{{- end -}}
{{- if not (has $authentication (list "" "credentials" "entraId")) -}}
{{- fail (printf "global.messaging.external.authentication must be credentials or entraId, got: %s" $authentication) -}}
{{- end -}}
{{- if and (or (eq $type "servicebus") (eq $authentication "entraId")) (not .Values.global.messaging.external.enabled) -}}
{{- fail "global.messaging.external.brokerType: servicebus or authentication: entraId requires global.messaging.external.enabled: true, which reaches both Core and the scheduler" -}}
{{- end -}}
{{- $type | default "rabbitmq" -}}
{{- end -}}

{{/*
Whether Core, the scheduler and the time-quality monitor authenticate to an external Service Bus with Entra ID rather
than with the broker credentials. Returns "true" or "".
*/}}
{{- define "ilm.messaging.entraId" -}}
{{- $type := include "ilm.messaging.brokerType" . -}}
{{- if eq (.Values.global.messaging.external.authentication | default "") "entraId" -}}
{{- if ne $type "servicebus" -}}
{{- fail "global.messaging.external.authentication: entraId requires global.messaging.external.brokerType: servicebus" -}}
{{- end -}}
true
{{- end -}}
{{- end -}}

{{/*
BROKER_TYPE and BROKER_URL for an external Service Bus. A variable that additionalEnv.variables already sets is left to
it, so a custom broker URL keeps working and no variable is rendered twice.
*/}}
{{- define "ilm.messaging.serviceBusEnv" -}}
{{- if eq (include "ilm.messaging.brokerType" .) "servicebus" -}}
{{- $url := include "ilm.messaging.serviceBusUrl" . -}}
{{- $names := list -}}
{{- range concat (.Values.global.additionalEnv.variables | default list) (.Values.additionalEnv.variables | default list) -}}
{{- $names = append $names (tpl (toString (.name | default "")) $) -}}
{{- end -}}
{{- if not (has "BROKER_TYPE" $names) }}
- name: BROKER_TYPE
  value: "SERVICEBUS"
{{- end }}
{{- if not (has "BROKER_URL" $names) }}
- name: BROKER_URL
  value: {{ $url | quote }}
{{- end }}
{{- end -}}
{{- end -}}

{{/* The plain AMQPS URL of an external Service Bus namespace, from global values only like the scheduler's. */}}
{{- define "ilm.messaging.serviceBusUrl" -}}
{{- $host := .Values.global.messaging.external.host -}}
{{- $port := .Values.global.messaging.external.amqp.port -}}
{{- if not (and $host $port) -}}
{{- fail "global.messaging.external.host and global.messaging.external.amqp.port are required when the broker type is servicebus" -}}
{{- end -}}
{{- printf "amqps://%s:%v" $host $port -}}
{{- end -}}

{{/*
The time-quality monitor sidecar's env: the chart's variables, then its own additionalEnv.variables, which replace a chart
variable of the same name so that none renders twice. Under Entra ID the sidecar gets no broker username or password, so it can
start only with Entra ID settings of its own.
*/}}
{{- define "ilm.timeQualityMonitor.env" -}}
{{- $ctx := .context -}}
{{- $own := $ctx.Values.timeQualityMonitor.additionalEnv | default dict -}}
{{- $variables := $own.variables | default list -}}
{{- $entraId := include "ilm.messaging.entraId" $ctx -}}
{{- if and $entraId (not (or $variables $own.configMaps $own.secrets)) -}}
{{- fail "timeQualityMonitor.additionalEnv must give the time-quality monitor its Entra ID settings when global.messaging.external.authentication is entraId, as it then gets no broker username or password" -}}
{{- end -}}
{{- $secretName := include "ilm.messagingSecretName" $ctx -}}
{{- $env := list (dict "name" "LISTEN_PORT" "value" (toString .port)) -}}
{{- $env = append $env (dict "name" "LOG_LEVEL" "value" (toString $ctx.Values.timeQualityMonitor.logging.level)) -}}
{{- $env = append $env (dict "name" "BROKER_HOST" "valueFrom" (dict "configMapKeyRef" (dict "name" "messaging-configmap" "key" "messaging.host"))) -}}
{{- $env = append $env (dict "name" "BROKER_PORT" "valueFrom" (dict "configMapKeyRef" (dict "name" "messaging-configmap" "key" "messaging.amqp.port"))) -}}
{{- if not $entraId -}}
{{- $env = append $env (dict "name" "BROKER_USERNAME" "valueFrom" (dict "secretKeyRef" (dict "name" $secretName "key" "messaging.time-quality-monitor.username"))) -}}
{{- $env = append $env (dict "name" "BROKER_PASSWORD" "valueFrom" (dict "secretKeyRef" (dict "name" $secretName "key" "messaging.time-quality-monitor.password"))) -}}
{{- end -}}
{{- $env = append $env (dict "name" "BROKER_VIRTUAL_HOST" "value" (pluck "virtualHost" $ctx.Values.global.messaging $ctx.Values.messaging | compact | first | default "/" | toString)) -}}
{{- /* The plain URL, never Core's additionalEnv override: a failover:(...) form is for Core's Java client. */ -}}
{{- if eq (include "ilm.messaging.brokerType" $ctx) "servicebus" -}}
{{- $env = append $env (dict "name" "BROKER_TYPE" "value" "SERVICEBUS") -}}
{{- $env = append $env (dict "name" "BROKER_URL" "value" (include "ilm.messaging.serviceBusUrl" $ctx)) -}}
{{- end -}}
{{- $names := list -}}
{{- range $variables -}}
{{- $names = append $names (tpl (toString (.name | default "")) $ctx) -}}
{{- end -}}
{{- $kept := list -}}
{{- range $env -}}
{{- if not (has .name $names) -}}
{{- $kept = append $kept . -}}
{{- end -}}
{{- end -}}
{{- if $kept -}}
{{- toYaml $kept -}}
{{- end -}}
{{- if $variables }}
{{ include "chart-lib.customizations.render.yaml" (dict "parts" (list $variables) "context" $ctx) }}
{{- end -}}
{{- end -}}

{{/* The time-quality monitor sidecar's envFrom, from its own additionalEnv only. */}}
{{- define "ilm.timeQualityMonitor.envFrom" -}}
{{- $own := .Values.timeQualityMonitor.additionalEnv | default dict -}}
{{- include "chart-lib.customizations.render.configMapEnv" (dict "parts" (list $own.configMaps) "context" $) }}
{{- include "chart-lib.customizations.render.secretEnv" (dict "parts" (list $own.secrets) "context" $) }}
{{- end -}}

{{/* Whether the MCP server is installed (global.mcp.enabled). Returns "true" or "". */}}
{{- define "ilm.mcp.enabled" -}}
{{- if .Values.global.mcp.enabled -}}true{{- end -}}
{{- end -}}

{{/*
Whether MCP's users sign in through the bundled Keycloak (global.mcp.identity.mode managed), which the realm import and
the provider registration then prepare for MCP. Returns "true" or "".
*/}}
{{- define "ilm.mcp.managed" -}}
{{- if and (include "ilm.mcp.enabled" .) (eq .Values.global.mcp.identity.mode "managed") -}}true{{- end -}}
{{- end -}}

{{/*
The members of the bundled provider's registration that make ilm-mcp its allowed delegate, while MCP is managed; empty
otherwise. Core registers the provider only when it starts, so its pod carries their hash and restarts when they change.
*/}}
{{- define "ilm.mcp.delegateFields" -}}
{{- if eq (include "ilm.mcp.managed" .) "true" -}}
"allowedDelegates": ["ilm-mcp"],
"delegateClaim": "client_id",
{{- end -}}
{{- end -}}

{{/*
Check the MCP values that this chart reads and the MCP chart cannot see. Managed mode takes its client secret from exactly
one of global.mcp.clientSecret and global.mcp.clientSecretRef. External mode takes its provider from mcpServer.security,
so it refuses the managed-only values global.mcp.clientSecretRef and global.mcp.delegation.group instead of ignoring them,
and a client Secret named like the managed one, which Helm deletes once this chart stops rendering it. The MCP chart checks
its own values, among them that external mode sets exactly one of global.mcp.clientSecret and
mcpServer.security.clientSecretRef.name. Call once while MCP is enabled.
*/}}
{{- define "ilm.mcp.validate" -}}
{{- $mcp := .Values.global.mcp -}}
{{- $ref := $mcp.clientSecretRef | default dict -}}
{{- if eq (include "ilm.mcp.managed" .) "true" -}}
{{- if eq (empty $mcp.clientSecret) (empty $ref) -}}
{{- fail "global.mcp.identity.mode managed needs exactly one of global.mcp.clientSecret and global.mcp.clientSecretRef" -}}
{{- end -}}
{{- if $ref -}}
{{- if not (and $ref.name $ref.key) -}}
{{- fail "global.mcp.clientSecretRef requires name and key" -}}
{{- end -}}
{{- if eq $ref.name "mcp-server-secret" -}}
{{- fail "global.mcp.clientSecretRef.name must differ from the chart-managed mcp-server-secret; create the existing Secret under a new name before upgrading" -}}
{{- end -}}
{{- if not (.Values.keycloakInternal.realmImport | default dict).existingSecret -}}
{{- fail "keycloakInternal.realmImport.existingSecret is required with global.mcp.clientSecretRef" -}}
{{- end -}}
{{- end -}}
{{- else if eq $mcp.identity.mode "external" -}}
{{- range $name, $value := dict "global.mcp.clientSecretRef" $ref "global.mcp.delegation.group" ($mcp.delegation | default dict).group -}}
{{- if $value -}}
{{- fail (printf "%s cannot be set with global.mcp.identity.mode external" $name) -}}
{{- end -}}
{{- end -}}
{{- if eq .Values.mcpServer.security.clientSecretRef.name "mcp-server-secret" -}}
{{- fail "mcpServer.security.clientSecretRef.name must differ from the chart-managed mcp-server-secret; use a Secret with another name" -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{/*
The client certificate header. global.auth.header.certificate takes precedence because the gateway subchart sees
only global values, and its rollout checksum restarts Kong when the header changes only through that key.
*/}}
{{- define "ilm.clientCertHeader" -}}
{{- dig "auth" "header" "certificate" "" .Values.global | default .Values.auth.header.certificate -}}
{{- end -}}
