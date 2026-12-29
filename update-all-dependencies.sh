#!/bin/sh
set -e

# this also pulls the library chart chart-lib and the charts that are released from their own repositories
# (charts/ilm/Chart.yaml names them) from the registry
echo "Updating dependencies for ilm..."
helm dependency update charts/ilm --skip-refresh
