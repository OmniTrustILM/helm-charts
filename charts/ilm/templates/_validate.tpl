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
{{- if hasKey $.Subcharts (first $path) -}}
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
Fail when the Ingress is on without the gateway that it points to, and when the values lack its class, a host name or, for nginx, one of the annotations that were defaults. An
empty annotation is a decision to leave it out.
*/}}
{{- define "ilm.validate.ingress" -}}
{{- if .Values.ingress.enabled -}}
{{- if not (hasKey .Subcharts "apiGateway") -}}
{{- fail (printf "\n\ningress.enabled (true) requires global.apiGateway.enabled: an Ingress cannot rewrite paths, so it can only send everything to the API gateway. Set ingress.enabled to false and route the public paths with gatewayApi.enabled or with an edge of your own, see %s\n" (include "ilm.routesPage" .)) -}}
{{- end -}}
{{- $keys := .Files.Get "moved-keys.yaml" | fromYaml -}}
{{- $former := dict -}}
{{- range $keys.former_defaults -}}
{{- $_ := set $former .key .value -}}
{{- end -}}
{{- $class := get $former "ingress.class" -}}
{{- $help := printf "To add the former defaults to the values file, convert it with %s, see %s" $keys.converter $keys.note -}}
{{- if not .Values.ingress.class -}}
{{- fail (printf "\n\ningress.enabled (true) requires ingress.class, the name of the IngressClass of your Ingress controller. The former default was %s.\n\n%s\n" $class $help) -}}
{{- end -}}
{{- if not .Values.global.hostName -}}
{{- fail "ingress.enabled (true) requires a host name: set global.hostName" -}}
{{- end -}}
{{- if eq (toString .Values.ingress.class) $class -}}
{{- $lines := list -}}
{{- range $key, $value := get $former "ingress.annotations" -}}
{{- if not (hasKey ($.Values.ingress.annotations | default dict) $key) -}}
{{- $lines = append $lines (printf "    %s: %q" $key $value) -}}
{{- end -}}
{{- end -}}
{{- if $lines -}}
{{- fail (printf "\n\ningress.class is %s, and ingress.annotations lacks these annotations, which were defaults before:\n\n%s\n\nSet each of them. An empty value leaves the annotation out.\n\n%s\n" $class (join "\n" $lines) $help) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{/*
Fail when the HTTPRoute is on without a Gateway, which would route nothing, or without a host name.
*/}}
{{- define "ilm.validate.gatewayApi" -}}
{{- $gatewayApi := .Values.gatewayApi | default dict -}}
{{- if not (or (kindIs "bool" $gatewayApi.enabled) (kindIs "invalid" $gatewayApi.enabled)) -}}
{{- fail (printf "gatewayApi.enabled must be true or false without quotes, not %s: a template takes every text as true" (toJson $gatewayApi.enabled)) -}}
{{- end -}}
{{- if and $gatewayApi.enabled (not (or $gatewayApi.hostnames .Values.global.hostName)) -}}
{{- fail "gatewayApi.enabled (true) requires a host name: set global.hostName or gatewayApi.hostnames" -}}
{{- end -}}
{{- if and $gatewayApi.enabled (not $gatewayApi.parentRefs) -}}
{{- fail (printf "\n\ngatewayApi.enabled (true) requires gatewayApi.parentRefs, the Gateway that the HTTPRoute attaches to. The chart creates no Gateway, see %s\n" (include "ilm.routesPage" .)) -}}
{{- end -}}
{{- end -}}

{{/*
Fail when a component has a test certificate in its own trusted certificates. Core checks its own and the global ones.
*/}}
{{- define "ilm.validate.testCertificates" -}}
{{- $demo := (.Values.core.demo).enabled -}}
{{- if not (or (kindIs "bool" $demo) (kindIs "invalid" $demo)) -}}
{{- fail (printf "core.demo.enabled must be true or false without quotes, not %s: a template takes every text as true" (toJson $demo)) -}}
{{- end -}}
{{- range $name, $_ := omit .Values "core" "global" -}}
{{- $key := printf "%s.trusted.certificates" $name -}}
{{- include "core.refuseTestCertificates" (list $.Subcharts.core $key (include "ilm.validate.lookup" (list $.Values $key) | fromJson).value) -}}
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
{{- fail "global.keycloak.enabled (true) requires a host name: set global.hostName" -}}
{{- end -}}
{{- if (.Values.ejbcaNgConnector).enabled -}}
{{- fail "ejbcaNgConnector.enabled is true, but this chart no longer contains the EJBCA NG connector. Upgrading would remove the running connector. Follow https://github.com/OmniTrustILM/helm-charts/blob/main/charts/ilm/docs/upgrading.md#ejbca-ng-connector-removed, then set ejbcaNgConnector.enabled to false" -}}
{{- end -}}
{{- end -}}
