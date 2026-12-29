#!/bin/sh
set -e

# first, update dependencies for all sub-charts; this also pulls the library chart chart-lib, which is released from
# OmniTrustILM/helm-common, from the registry

echo "Updating dependencies for utils-service..."
helm dependency update charts/utils-service --skip-refresh

# finally, update ilm umbrella chart; this also pulls the charts that are released from their own repositories
# (charts/ilm/Chart.yaml names them) from the registry
echo "Updating dependencies for ilm..."
helm dependency update charts/ilm --skip-refresh
