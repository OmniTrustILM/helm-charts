#!/bin/sh
set -e

# first, update dependencies for all sub-charts; this also pulls the library chart chart-lib, which is released from
# OmniTrustILM/helm-common, from the registry

echo "Updating dependencies for api-gateway-kong..."
helm dependency update charts/api-gateway-kong --skip-refresh

echo "Updating dependencies for auth-opa-policies..."
helm dependency update charts/auth-opa-policies --skip-refresh

echo "Updating dependencies for auth-service..."
helm dependency update charts/auth-service --skip-refresh

echo "Updating dependencies for ct-logs-discovery-provider..."
helm dependency update charts/ct-logs-discovery-provider --skip-refresh

echo "Updating dependencies for external-authority-provider..."
helm dependency update charts/external-authority-provider --skip-refresh

echo "Updating dependencies for fe-administrator..."
helm dependency update charts/fe-administrator --skip-refresh

echo "Updating dependencies for hashicorp-vault-connector..."
helm dependency update charts/hashicorp-vault-connector --skip-refresh

echo "Updating dependencies for keycloak-internal..."
helm dependency update charts/keycloak-internal --skip-refresh

echo "Updating dependencies for messaging-rabbitmq..."
helm dependency update charts/messaging-rabbitmq --skip-refresh

echo "Updating dependencies for pyadcs-connector..."
helm dependency update charts/pyadcs-connector --skip-refresh

echo "Updating dependencies for pg-bouncer..."
helm dependency update charts/pg-bouncer --skip-refresh

echo "Updating dependencies for scheduler-service..."
helm dependency update charts/scheduler-service --skip-refresh

echo "Updating dependencies for utils-service..."
helm dependency update charts/utils-service --skip-refresh

echo "Updating dependencies for provisioning-rabbitmq..."
helm dependency update charts/provisioning-rabbitmq --skip-refresh

# finally, update ilm umbrella chart; this also pulls the charts that are released from their own repositories
# (charts/ilm/Chart.yaml names them) from the registry
echo "Updating dependencies for ilm..."
helm dependency update charts/ilm --skip-refresh
