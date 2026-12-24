{{/*
Expand the name of the chart.
*/}}
{{- define "scheduler-service.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this (by the DNS naming spec).
If release name contains chart name it will be used as a full name.
*/}}
{{- define "scheduler-service.fullname" -}}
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
{{- define "scheduler-service.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "scheduler-service.labels" -}}
helm.sh/chart: {{ include "scheduler-service.chart" . }}
{{ include "scheduler-service.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Selector labels
*/}}
{{- define "scheduler-service.selectorLabels" -}}
app.kubernetes.io/name: {{ include "scheduler-service.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Create the name of the service account to use
*/}}
{{- define "scheduler-service.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "scheduler-service.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{/*
Return the image name
*/}}
{{- define "scheduler-service.image" -}}
{{ include "chart-lib.images.image" (dict "image" .Values.image "global" .Values.global) }}
{{- end -}}

{{/*
Return the image name of the messaging-service
*/}}
{{- define "scheduler-service.curl.image" -}}
{{ include "chart-lib.images.image" (dict "image" .Values.curl.image "global" .Values.global) }}
{{- end -}}

{{/*
Return the image pull secret names
*/}}
{{- define "scheduler-service.imagePullSecrets" -}}
{{ include "chart-lib.images.pullSecrets" (dict "images" (list .Values.image) "global" .Values.global) }}
{{- end -}}

{{/*
Retun the ephemeral volume configuration
*/}}
{{- define "scheduler-service.ephemeralVolume" -}}
{{ include "chart-lib.volumes.ephemeral" (dict "volumes" .Values.volumes "global" .Values.global.volumes) }}
{{- end -}}

{{/*
Render init containers, if any
*/}}
{{- define "scheduler-service.customization.initContainers" -}}
{{- include "chart-lib.customizations.render.yaml" ( dict "parts" (list .Values.global.initContainers .Values.initContainers) "context" $ ) }}
{{- end -}}

{{/*
Render sidecar containers, if any
*/}}
{{- define "scheduler-service.customization.sidecarContainers" -}}
{{- include "chart-lib.customizations.render.yaml" ( dict "parts" (list .Values.global.sidecarContainers .Values.sidecarContainers) "context" $ ) }}
{{- end -}}

{{/*
Render additional volumes, if any
*/}}
{{- define "scheduler-service.customization.volumes" -}}
{{- include "chart-lib.customizations.render.yaml" ( dict "parts" (list .Values.global.additionalVolumes .Values.additionalVolumes) "context" $ ) }}
{{- end -}}

{{/*
Render additional volume mounts, if any
*/}}
{{- define "scheduler-service.customization.volumeMounts" -}}
{{- include "chart-lib.customizations.render.yaml" ( dict "parts" (list .Values.global.additionalVolumeMounts .Values.additionalVolumeMounts) "context" $ ) }}
{{- end -}}

{{/*
Render customized ports, if any
*/}}
{{- define "scheduler-service.customization.ports" -}}
{{- include "chart-lib.customizations.render.yaml" ( dict "parts" (list .Values.global.additionalPorts .Values.additionalPorts) "context" $ ) }}
{{- end -}}

{{/*
Render customized environment variables, if any
*/}}
{{- define "scheduler-service.customization.env" -}}
{{- include "chart-lib.customizations.render.yaml" ( dict "parts" (list .Values.global.additionalEnv.variables .Values.additionalEnv.variables) "context" $ ) }}
{{- end -}}

{{/*
Render customized environment variables from configmaps and secrets, if any
*/}}
{{- define "scheduler-service.customization.envFrom" -}}
{{- include "chart-lib.customizations.render.configMapEnv" ( dict "parts" (list .Values.global.additionalEnv.configMaps .Values.additionalEnv.configMaps) "context" $ ) }}
{{- include "chart-lib.customizations.render.secretEnv" ( dict "parts" (list .Values.global.additionalEnv.secrets .Values.additionalEnv.secrets) "context" $ ) }}
{{- end -}}

{{/*
Render customized command and arguments, if any
*/}}
{{- define "scheduler-service.image.command" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.image.command "context" $) }}
{{- end -}}

{{- define "scheduler-service.image.args" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.image.args "context" $) }}
{{- end -}}

{{- define "scheduler-service.curl.image.command" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.curl.image.command "context" $) }}
{{- end -}}

{{- define "scheduler-service.curl.image.args" -}}
{{- include "chart-lib.tplvalues.render" (dict "value" .Values.curl.image.args "context" $) }}
{{- end -}}

{{/* Preserve generated-name rules unless a global or local existing bundle is selected. */}}
{{- define "scheduler-service.messagingSecretName" -}}
{{- if and .Values.messaging.existingSecret (not .Values.global.messaging.existingSecret) (or .Values.messaging.local .Values.global.config.enabled) -}}
{{- fail "Use global.messaging.existingSecret for shared configuration or an embedded broker" -}}
{{- end -}}
{{- $existing := pluck "existingSecret" .Values.global.messaging .Values.messaging | compact | first -}}
{{- if $existing -}}
{{- $existing -}}
{{- else -}}
{{- if .Values.global.config.enabled -}}messaging-secret{{- else -}}messaging-secret-{{ .Chart.Name | lower }}{{- end -}}
{{- end -}}
{{- end -}}

{{/*
The dialect of an external broker: "rabbitmq" (the default) or "servicebus". While the scheduler shares the ilm chart's
messaging configuration, its local Service Bus values are refused and Service Bus needs the global external switch:
Core reads only the global ones.
*/}}
{{- define "scheduler-service.messaging.brokerType" -}}
{{- $enabled := pluck "enabled" .Values.global.messaging.external .Values.messaging.external | compact | first -}}
{{- if .Values.global.config.enabled -}}
{{- range $key := list "brokerType" "authentication" -}}
{{- if dig "external" $key "" $.Values.messaging -}}
{{- fail (printf "Set global.messaging.external.%s instead of the scheduler's own messaging.external.%s, so that Core and the scheduler agree" $key $key) -}}
{{- end -}}
{{- end -}}
{{- $enabled = .Values.global.messaging.external.enabled -}}
{{- end -}}
{{- $type := pluck "brokerType" .Values.global.messaging.external .Values.messaging.external | compact | first | default "" -}}
{{- $authentication := pluck "authentication" .Values.global.messaging.external .Values.messaging.external | compact | first | default "" -}}
{{- if not (has $type (list "" "rabbitmq" "servicebus")) -}}
{{- fail (printf "global.messaging.external.brokerType (or messaging.external.brokerType) must be rabbitmq or servicebus, got: %s" $type) -}}
{{- end -}}
{{- if not (has $authentication (list "" "credentials" "entraId")) -}}
{{- fail (printf "global.messaging.external.authentication (or messaging.external.authentication) must be credentials or entraId, got: %s" $authentication) -}}
{{- end -}}
{{- if and (or (eq $type "servicebus") (eq $authentication "entraId")) (not $enabled) -}}
{{- fail "global.messaging.external.brokerType: servicebus or authentication: entraId requires global.messaging.external.enabled: true (messaging.external.enabled for the chart used on its own)" -}}
{{- end -}}
{{- $type | default "rabbitmq" -}}
{{- end -}}

{{/*
Whether the scheduler authenticates to an external Service Bus with Entra ID rather than with the broker credentials.
Returns "true" or "".
*/}}
{{- define "scheduler-service.messaging.entraId" -}}
{{- $type := include "scheduler-service.messaging.brokerType" . -}}
{{- if eq (pluck "authentication" .Values.global.messaging.external .Values.messaging.external | compact | first | default "") "entraId" -}}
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
{{- define "scheduler-service.messaging.serviceBusEnv" -}}
{{- if eq (include "scheduler-service.messaging.brokerType" .) "servicebus" -}}
{{- $host := pluck "host" .Values.global.messaging.external .Values.messaging.external | compact | first -}}
{{- $port := pluck "port" .Values.global.messaging.external.amqp .Values.messaging.external.amqp | compact | first -}}
{{- if not (and $host $port) -}}
{{- fail "global.messaging.external.host and global.messaging.external.amqp.port are required when the broker type is servicebus" -}}
{{- end -}}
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
  value: {{ printf "amqps://%s:%v" $host $port | quote }}
{{- end }}
{{- end -}}
{{- end -}}
