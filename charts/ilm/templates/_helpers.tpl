{{/*
Expand the name of the chart.
*/}}
{{- define "ilm.name" -}}
{{- default .Chart.Name .Values.core.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this (by the DNS naming spec).
If release name contains chart name it will be used as a full name.
*/}}
{{- define "ilm.fullname" -}}
{{- if .Values.core.fullnameOverride }}
{{- .Values.core.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.core.nameOverride }}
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
Non-empty when the register-admin hook renders. Gates the hook, its ServiceAccount, Role and RoleBinding.
*/}}
{{- define "ilm.registerAdmin.hook" -}}
{{- if and .Values.core.registerAdmin.enabled (eq .Values.core.registerAdmin.source "generated") }}true{{ end }}
{{- end }}

{{/*
The register-admin hook calls the Kubernetes API, so it runs under its own account. Core's account
(core.serviceAccount.name, which carries core.serviceAccount.annotations) gets none of the hook's rights.
*/}}
{{- define "ilm.registerAdmin.serviceAccountName" -}}
ilm-register-admin-sa
{{- end }}

{{/*
Resolve the effective Core workload type, applying the default once.
Consumed by NOTES.txt.
*/}}
{{- define "ilm.workloadType" -}}
{{- .Values.core.workloadType | default "Deployment" -}}
{{- end -}}

{{/*
Resolve the effective replica count of Core (global overrides local). Single source of truth consumed
by register-connectors-job.yaml and ilm.core.multiReplica so the order lives in one place.
*/}}
{{- define "ilm.core.effectiveReplicaCount" -}}
{{- include "chart-lib.util.replicaCount" (dict "parts" (list .Values.global.replicaCount .Values.core.replicaCount)) -}}
{{- end -}}

{{/*
Whether Core is configured for multiple replicas (effective replicaCount > 1, or autoscaling
enabled with maxReplicas > 1). Returns "true" or "". Consumed by NOTES.txt.
*/}}
{{- define "ilm.core.multiReplica" -}}
{{- $replicaCount := include "ilm.core.effectiveReplicaCount" . -}}
{{- $autoscalingEnabled := .Values.core.autoscaling.enabled -}}
{{- $maxReplicas := .Values.core.autoscaling.maxReplicas -}}
{{- if or (gt (int $replicaCount) 1) (and $autoscalingEnabled (gt (int $maxReplicas) 1)) -}}true{{- end -}}
{{- end -}}

{{/*
Validate autoscaling configuration. Call once from any template that processes autoscaling.
*/}}
{{- define "ilm.core.validateAutoscaling" -}}
{{- if and .Values.core.autoscaling.enabled (lt (int .Values.core.autoscaling.maxReplicas) 1) -}}
{{- fail (printf "core.autoscaling.maxReplicas must be a positive integer, got: %v" .Values.core.autoscaling.maxReplicas) -}}
{{- end -}}
{{- end -}}

{{/*
Return the image name of the curl
*/}}
{{- define "ilm.curl.image" -}}
{{ include "chart-lib.images.image" (dict "image" .Values.core.curl.image "global" .Values.global) }}
{{- end -}}

{{/*
Return the image name of the kubectl
*/}}
{{- define "ilm.kubectl.image" -}}
{{ include "chart-lib.images.image" (dict "image" .Values.kubectl.image "global" .Values.global) }}
{{- end -}}

{{/*
The nodes for the registration jobs of this chart
*/}}
{{- define "ilm.jobs.placement" -}}
{{- with .Values.nodeSelector }}
nodeSelector: {{- toYaml . | nindent 2 }}
{{- end }}
{{- with .Values.tolerations }}
tolerations: {{- toYaml . | nindent 2 }}
{{- end }}
{{- with .Values.affinity }}
affinity: {{- toYaml . | nindent 2 }}
{{- end }}
{{- end -}}

{{/*
Return the image pull secret names
*/}}
{{- define "ilm.imagePullSecrets" -}}
{{- $images := list .Values.core.image .Values.core.opa.image .Values.core.curl.image .Values.kubectl.image }}
{{- if .Values.core.timeQualityMonitor }}
{{- $images = append $images .Values.core.timeQualityMonitor.image }}
{{- end }}
{{ include "chart-lib.images.pullSecrets" (dict "images" $images "global" .Values.global) }}
{{- end -}}

{{/*
Return the ephemeral volume configuration
*/}}
{{- define "ilm.ephemeralVolume" -}}
{{ include "chart-lib.volumes.ephemeral" (dict "volumes" .Values.core.volumes "global" .Values.global.volumes) }}
{{- end -}}

{{/*
The command and the arguments of the curl image are values of Core, so a template in them sees the values of Core's
chart, as it does in Core's own pod.
*/}}
{{- define "ilm.curl.image.command" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.core.curl.image.command "context" .Subcharts.core) }}
{{- end -}}

{{- define "ilm.curl.image.args" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.core.curl.image.args "context" .Subcharts.core) }}
{{- end -}}

{{- define "ilm.kubectl.image.command" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.kubectl.image.command "context" $) }}
{{- end -}}

{{- define "ilm.kubectl.image.args" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.kubectl.image.args "context" $) }}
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
{{- if dig "external" $key "" $.Values.core.messaging -}}
{{- fail (printf "Set global.messaging.external.%s instead of core.messaging.external.%s, so that Core and the scheduler agree" $key $key) -}}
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
{{- dig "auth" "header" "certificate" "" .Values.global | default "ssl-client-cert" -}}
{{- end -}}

{{/*
The page that lists the public paths and what the edge must do on them.
*/}}
{{- define "ilm.routesPage" -}}
https://docs.otilm.com/docs/certificate-key/installation-guide/deployment/routes
{{- end -}}

{{/*
The rules of the HTTPRoute. With the API gateway everything goes to it. Without it each public path goes to its service;
the page of ilm.routesPage lists the same paths.

Only the MCP rule removes the client certificate header: Core reads it, and a filter on the rules of Core would also
remove the one that the Gateway has set.
*/}}
{{- define "ilm.gatewayApi.rules" -}}
{{- if hasKey .Subcharts "apiGateway" }}
- matches:
    - path: {type: PathPrefix, value: /}
  backendRefs:
    - {name: api-gateway-service, port: {{ .Values.apiGateway.service.consumer.port }}}
{{- else }}
{{- $core := printf "{name: core-service, port: %v}" .Values.core.service.port }}
- matches:
    - path: {type: PathPrefix, value: /api}
  backendRefs:
    - {{ $core }}
{{- $est := dict "path" "/.well-known/est" "target" "/api/v1/protocols/.well-known/est" }}
{{- /* A rule that replaces a prefix can have only one match, so EST has a rule for each method. */}}
{{- range list
      (dict "path" "/login" "target" "/api/login")
      (dict "path" "/logout" "target" "/api/logout")
      (dict "path" "/.well-known/oauth-protected-resource/api" "target" "/api/.well-known/oauth-protected-resource/api")
      (merge (dict "method" "GET") $est)
      (merge (dict "method" "POST") $est) }}
- matches:
    - path: {type: PathPrefix, value: {{ .path }}}
      {{- with .method }}
      method: {{ . }}
      {{- end }}
  filters:
    - type: URLRewrite
      urlRewrite: {path: {type: ReplacePrefixMatch, replacePrefixMatch: {{ .target }}}}
  backendRefs:
    - {{ $core }}
{{- end }}
{{- if hasKey .Subcharts "feAdministrator" }}
- matches:
    - path: {type: PathPrefix, value: /administrator}
  filters:
    - type: URLRewrite
      urlRewrite: {path: {type: ReplacePrefixMatch, replacePrefixMatch: /}}
  backendRefs:
    - {name: fe-administrator-service, port: {{ .Values.feAdministrator.service.port }}}
{{- end }}
{{- if hasKey .Subcharts "keycloakInternal" }}
- matches:
    - path: {type: PathPrefix, value: /kc}
  backendRefs:
    - {name: keycloak-internal-service, port: {{ .Values.keycloakInternal.service.port }}}
{{- end }}
{{- if and (hasKey .Subcharts "messagingService") .Values.global.messaging.remoteAccess }}
{{- $rabbitMq := printf "{name: messaging-service, port: %v}" .Values.messagingService.service.client.http.port }}
- matches:
    - path: {type: PathPrefix, value: /mq/}
  backendRefs:
    - {{ $rabbitMq }}
{{- /* RabbitMQ answers / with a redirect to /mq/. */}}
- matches:
    - path: {type: Exact, value: /mq}
  filters:
    - type: URLRewrite
      urlRewrite: {path: {type: ReplaceFullPath, replaceFullPath: /}}
  backendRefs:
    - {{ $rabbitMq }}
{{- end }}
{{- with .Subcharts.mcpServer }}
{{- $name := .Values.service.name | default (include "mcp-server.fullname" .) }}
- matches:
    - path: {type: PathPrefix, value: /mcp}
    - path: {type: PathPrefix, value: /.well-known/oauth-protected-resource/mcp}
    - path: {type: Exact, value: /.well-known/oauth-protected-resource}
  filters:
    - type: RequestHeaderModifier
      requestHeaderModifier: {remove: [{{ include "ilm.clientCertHeader" $ | quote }}]}
  backendRefs:
    - {name: {{ $name | quote }}, port: {{ .Values.service.port }}}
{{- end }}
{{- end }}
{{- end -}}
