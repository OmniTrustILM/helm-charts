# ILM-Helm-Charts

> This repository is part of the commercial open-source project ILM. You can find more information about the project at [ILM](https://github.com/OmniTrustILM/ilm) repository, including the contribution guide.

This repository contains [Helm](https://helm.sh/) charts as part of the ILM platform.

## Quick start

Use the [ILM Chart](charts/ilm) to deploy the platform.

## Structure of the charts

The charts are built in a way that you can install them separately, if you want.
There is one global [ILM Chart](charts/ilm) that acts as umbrella chart for the platform. You can use it to install complete platform including selected sub-charts as components of the platform.

### List of charts

**Library**
- [Chart Library](https://github.com/OmniTrustILM/helm-common/tree/main/charts/chart-lib)

**Core**
- [ILM](charts/ilm) (**umbrella chart**)
- [Auth Service](https://github.com/OmniTrustILM/auth/tree/main/deploy/charts/auth-service)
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

**Optional components**

- [Keycloak Internal](https://github.com/OmniTrustILM/keycloak-optimized/tree/main/deploy/charts/keycloak-internal) (internal Keycloak instance that can be used for authentication through OIDC and connect with various identity providers)
> :warning:
> For internal Keycloak to process request properly, it is important to have hostname of the ILM platform included in the DNS resolver.
> For local testing, you can upgrade the ILM chart with the `--set apiGateway.hostAliases.resolveInternalKeycloak=true`. This will resolve the internal Keycloak inside the cluster with proper IP address.

- [Utils Service](charts/utils-service) (service that provides various utility functions for the platform)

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

The dummy certificates are included by default in the values of the Helm charts. You can install platform with the dummy certificates and access its functions.
Dummy CA can be replaced anytime.
