{{/*
{"found": bool, "value": any} for a dotted path in the values; a missing or null value is "". Call with
(list .Values "a.b.c").
*/}}
{{- define "ilm.validate.lookup" -}}
{{- $node := index . 0 -}}
{{- $found := true -}}
{{- range splitList "." (index . 1) -}}
{{- if and $found (kindIs "map" $node) (hasKey $node .) -}}
{{- $node = index $node . -}}
{{- else -}}
{{- $found = false -}}
{{- $node = "" -}}
{{- end -}}
{{- end -}}
{{- dict "found" $found "value" (ternary "" $node (kindIs "invalid" $node)) | toJson -}}
{{- end -}}

{{/*
Fail with every value that is still at a place that the chart no longer reads.
*/}}
{{- define "ilm.validate.movedKeys" -}}
{{- $keys := .Files.Get "moved-keys.yaml" | fromYaml -}}
{{- $lines := list -}}
{{- range $keys.moved -}}
{{- if (include "ilm.validate.lookup" (list $.Values .old) | fromJson).found -}}
{{- $lines = append $lines (printf "  %s: moved to %s" .old .new) -}}
{{- end -}}
{{- end -}}
{{- range $keys.removed -}}
{{- if (include "ilm.validate.lookup" (list $.Values .old) | fromJson).found -}}
{{- $lines = append $lines (printf "  %s: removed, %s" .old .reason) -}}
{{- end -}}
{{- end -}}
{{- if $lines -}}
{{- fail (printf "\n\nThe chart no longer reads these values at their old place:\n\n%s\n\nConvert the values file with %s, see %s\n" (join "\n" $lines) $keys.converter $keys.note) -}}
{{- end -}}
{{- end -}}

{{/*
Fail with every value that two charts hold and that differs, also when only the type differs: a template takes the
text "false" as true. The values of a disabled subchart are not compared, because nothing reads them and they lack the
defaults of that subchart.
*/}}
{{- define "ilm.validate.pairedKeys" -}}
{{- $lines := list -}}
{{- range (.Files.Get "moved-keys.yaml" | fromYaml).paired -}}
{{- $path := splitList "." .value -}}
{{- if or (eq (len $path) 1) (hasKey $.Subcharts (first $path)) -}}
{{- $value := (include "ilm.validate.lookup" (list $.Values .value) | fromJson).value | toJson -}}
{{- $copy := (include "ilm.validate.lookup" (list $.Values .copy) | fromJson).value | toJson -}}
{{- if ne $value $copy -}}
{{- $lines = append $lines (printf "  %s (%s) and %s (%s)" .value $value .copy $copy) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- if $lines -}}
{{- fail (printf "\n\nThese values must be equal, because a subchart cannot read the values of another chart:\n\n%s\n" (join "\n" $lines)) -}}
{{- end -}}
{{- end -}}

{{/*
The checks that need the values of more than one chart.
*/}}
{{- define "ilm.validate.platform" -}}
{{- if kindIs "invalid" .Values.global.replicaCount -}}
{{- fail "global.replicaCount must not be null: every chart would take its own default of it. To use the replicaCount of each component, set it to \"\"" -}}
{{- end -}}
{{- $provisioning := ((.Values.global.provisioning).rabbitMq).enabled -}}
{{- /* Helm installs a dependency whose condition is null, also where the template then sees the default. */ -}}
{{- if and (hasKey .Subcharts "provisioningRabbitMq") (not $provisioning) -}}
{{- fail "global.provisioning.rabbitMq.enabled must be true or false: without it Helm installs the bundled provisioning service. Do not set it, or a block around it, to null" -}}
{{- end -}}
{{- if and (eq (include "ilm.messaging.brokerType" .) "servicebus") $provisioning -}}
{{- fail "global.provisioning.rabbitMq.enabled (true) requires a RabbitMQ broker; disable it when global.messaging.external.brokerType is servicebus" -}}
{{- end -}}
{{- if and .Values.global.proxy.enabled $provisioning (not .Values.global.provisioning.apiUrl) -}}
{{- $exchange := (include "ilm.validate.lookup" (list .Values "global.provisioning.queue.exchange") | fromJson).value -}}
{{- $bootstrapExchange := .Values.provisioningRabbitMq.bootstrap.proxy.exchange -}}
{{- if and $exchange (ne (toString $exchange) (toString $bootstrapExchange)) -}}
{{- fail (printf "global.provisioning.queue.exchange (%q) must match provisioningRabbitMq.bootstrap.proxy.exchange (%q) when the in-cluster provisioning service is used" (toString $exchange) (toString $bootstrapExchange)) -}}
{{- end -}}
{{- end -}}
{{- if and .Values.global.keycloak.enabled (not .Values.global.hostName) -}}
{{- fail "global.keycloak.enabled (true) requires global.hostName: Keycloak and Core do not read the top-level hostName" -}}
{{- end -}}
{{- if (.Values.ejbcaNgConnector).enabled -}}
{{- fail "ejbcaNgConnector.enabled is true, but this chart no longer contains the EJBCA NG connector. Upgrading would remove the running connector. Follow https://github.com/OmniTrustILM/helm-charts/blob/main/charts/ilm/docs/upgrading.md#ejbca-ng-connector-removed, then set ejbcaNgConnector.enabled to false" -}}
{{- end -}}
{{- end -}}
