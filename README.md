# ILM-Helm-Charts

> This repository is part of the commercial open-source project ILM. You can find more information about the project at [ILM](https://github.com/OmniTrustILM/ilm) repository, including the contribution guide.

This repository contains [Helm](https://helm.sh/) charts as part of the ILM platform.

## Quick start

Use the [ILM Chart](charts/ilm) to deploy the platform.

## Structure of the charts

The charts are built in a way that you can install them separately, if you want.
This repository holds only the umbrella chart. Every other chart is maintained and released in the repository of its component.
There is one global [ILM Chart](charts/ilm) that acts as umbrella chart for the platform. You can use it to install complete platform including selected sub-charts as components of the platform.

### List of charts

**Library**
- [Chart Library](https://github.com/OmniTrustILM/helm-common/tree/main/charts/chart-lib)

**Core**
- [ILM](charts/ilm) (**umbrella chart**)
- [Core](https://github.com/OmniTrustILM/core/tree/main/deploy/charts/core)
- [Auth Service](https://github.com/OmniTrustILM/auth/tree/main/deploy/charts/auth-service)
- [Scheduler Service](https://github.com/OmniTrustILM/scheduler/tree/main/deploy/charts/scheduler-service)
- [Auth OPA Policies](https://github.com/OmniTrustILM/auth-opa-policies/tree/main/deploy/charts/auth-opa-policies)
- [Messaging RabbitMQ](https://github.com/OmniTrustILM/messaging-rabbitmq/tree/main/deploy/charts/messaging-rabbitmq)

**API Gateways**
- [API Gateway Kong](https://github.com/OmniTrustILM/api-gateway-kong/tree/main/deploy/charts/api-gateway-kong)

**Front ends**
- [FE Administrator](https://github.com/OmniTrustILM/fe-administrator/tree/main/deploy/charts/fe-administrator)

**Connectors**
- [Common Credential Provider](https://github.com/OmniTrustILM/common-credential-provider/tree/main/deploy/charts/common-credential-provider)
- [PyADCS Connector](https://github.com/OmniTrustILM/pyadcs-connector/tree/main/deploy/charts/pyadcs-connector)
- [HashiCorp Vault Connector](https://github.com/OmniTrustILM/hashicorp-vault-connector/tree/main/deploy/charts/hashicorp-vault-connector)
- [X.509 Compliance Provider](https://github.com/OmniTrustILM/x509-compliance-provider/tree/main/deploy/charts/x509-compliance-provider)
- [Network Discovery Provider](https://github.com/OmniTrustILM/ip-discovery-provider/tree/main/deploy/charts/network-discovery-provider)
- [Cryptosense Discovery Provider](https://github.com/OmniTrustILM/cryptosense-discovery-provider/tree/main/deploy/charts/cryptosense-discovery-provider)
- [CT Logs Discovery Provider](https://github.com/OmniTrustILM/ct-logs-discovery-provider/tree/main/deploy/charts/ct-logs-discovery-provider)
- [Keystore Entity Provider](https://github.com/OmniTrustILM/keystore-entity-provider/tree/main/deploy/charts/keystore-entity-provider)
- [Software Cryptography Provider](https://github.com/OmniTrustILM/software-cryptography-provider/tree/main/deploy/charts/software-cryptography-provider)
- [Email Notification Provider](https://github.com/OmniTrustILM/email-notification-provider/tree/main/deploy/charts/email-notification-provider)
- [Webhook Notification Provider](https://github.com/OmniTrustILM/webhook-notification-provider/tree/main/deploy/charts/webhook-notification-provider)
- External Authority Provider, OTPKI Connector and Timestamp Formatting Connector (their repositories are private)

**Optional components**

- [MCP Server](https://github.com/OmniTrustILM/mcp-server/tree/main/deploy/charts/mcp-server)
- [PgBouncer](https://github.com/OmniTrustILM/pg-bouncer/tree/main/deploy/charts/pg-bouncer)
- [Provisioning RabbitMQ](https://github.com/OmniTrustILM/provisioning-rabbitmq/tree/main/deploy/charts/provisioning-rabbitmq)
- [Keycloak Internal](https://github.com/OmniTrustILM/keycloak-optimized/tree/main/deploy/charts/keycloak-internal) (internal Keycloak instance that can be used for authentication through OIDC and connect with various identity providers)
> :warning:
> For internal Keycloak to process request properly, it is important to have hostname of the ILM platform included in the DNS resolver.
> For local testing, you can upgrade the ILM chart with the `--set apiGateway.hostAliases.resolveInternalKeycloak=true`. This will resolve the internal Keycloak inside the cluster with proper IP address.

## Release

The umbrella chart packages copies of the charts it depends on, so it is released last. Release a chart only when it changed, in this order:

1. [`chart-lib`](https://github.com/OmniTrustILM/helm-common)
2. [`messaging-rabbitmq`](https://github.com/OmniTrustILM/messaging-rabbitmq), which `scheduler-service` and `provisioning-rabbitmq` also use
3. the other charts, in any order, each with the release of its component. The chart of [`core`](https://github.com/OmniTrustILM/core) is one of them: one tag publishes its image and its chart
4. the umbrella chart in this repository

To release the umbrella chart:

1. Create a branch `release/X.Y.Z` from `main`.
2. Run `./list-chart-versions.sh`. It lists every pinned chart with its repository and its latest release. Pin the released versions in `charts/ilm/Chart.yaml`. A development version is replaced by the release of the same version (`1.3.0-develop` by `1.3.0`): when the latest release is older, release the chart from its repository first, because the older release can lack what this chart needs. When the pin of `core` changes, update the default of `core.image.tag` in `charts/ilm/docs/configurable-parameters.md` to the one of that chart. On a `release*` branch the script fails while a development version is pinned. It does not check that a pinned version is in the registry.
3. Set `version` of the chart and, for a new platform version, `appVersion`. Then run `./update-all-dependencies.sh` and commit `Chart.lock`. The script fails with `not found` while a pinned version is not released yet.
4. Lint the chart, render it with each file in `charts/ilm/ci/`, and test the upgrade from the previous release.
5. Merge the pull request, then push the tag `X.Y.Z` on the merge commit. The tag publishes the chart.

Between releases, a chart that changes in another repository does not publish the umbrella chart again:

- When the chart has a new version, change its version in `charts/ilm/Chart.yaml`, run `./update-all-dependencies.sh` and commit `Chart.lock`. The merge publishes the umbrella chart.
- When the chart was published again with the same development version, run the workflow `Publish Charts` by hand on `main`.

## Private containers

Some charts may use container images that are part of the private repositories.
In this case it is necessary to provide reference to secret as part of the `imagePullSecrets`.

You can use the following command to create such secret in your namespace:
```bash
kubectl create secret docker-registry regcred --docker-server=<your-registry-server> --docker-username=<your-name> --docker-password=<your-pword> --docker-email=<your-email>
```

For more information, see [Create a Secret by providing credentials on the command line](https://kubernetes.io/docs/tasks/configure-pod-container/pull-image-private-registry/#create-a-secret-by-providing-credentials-on-the-command-line).

## ILM Dummy Root CA and certificates

The dummy certification authority is pre-built in this repository that can be used for development and testing purposes.
You can find it in the [dummy-certificates](dummy-certificates).

The charts do not use the dummy certificates by default. For a demo or for development, set `core.demo.enabled: true` to install the platform with them.
Their private keys are public, so never use them in production.
