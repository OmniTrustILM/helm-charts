{{/*
Retrieves the RabbitMQ configuration for the messaging service.

Inputs:
- global: global configuration
- messagingService: messaging service configuration

Example:
{{ include "messaging-rabbitmq.rabbitmq.conf" ( dict "global" .Values.global "messagingService" .Values ) }}
*/}}
{{- define "messaging-rabbitmq.rabbitmq.conf" -}}
cluster_formation.peer_discovery_backend = rabbit_peer_discovery_k8s
cluster_formation.k8s.host = kubernetes.default
queue_master_locator=min-masters

## Quorum queues: grow each queue to three members as nodes join, and keep the
## write-ahead log small enough for a volume that keeps the former 100Mi default
quorum_queue.continuous_membership_reconciliation.enabled = true
quorum_queue.continuous_membership_reconciliation.target_group_size = 3
quorum_queue.wal_max_size_bytes = 33554432

## Logging to console
log.console = true
log.console.level = {{ .messagingService.logging.level }}
log.file = false

{{- if .global.messaging.remoteAccess }}
## Management plugin
loopback_users = none
{{- end }}
{{- end }}
