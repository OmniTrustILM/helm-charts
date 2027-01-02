---
sidebar_position: 4
---

# Troubleshooting

## Timed out waiting for the condition

When the installation or upgrade fails with the following reason:
```bash
Error: INSTALLATION FAILED: failed post-install: timed out waiting for the condition
```
It is most probably because of reaching the default Helm timeout during deployment when Helm is trying to download all missing container images. This should not happen when you have all required container images already present on the target cluster.

If you are facing timeout issues, increase the Helm timeout using `--timeout` switch, for example:
```bash
helm install --namespace ilm -f ilm-values.yaml --set-file core.trusted.certificates=trusted-certificates.pem ilm-tlm oci://hub.omnitrustregistry.com/ilm-helm/ilm --timeout 1h
```

## It seems that I cannot log in with my generated administrator certificate

With `core.registerAdmin.source=generated`, the internal admin CA must be among the trusted certificates. To check, save the admin CA certificate to `admin-ca-certificate.pem` and compare it with the trusted certificates:

```bash
kubectl get secrets --namespace ilm admin-ca-keypair -o jsonpath='{.data.tls\.crt}' | base64 --decode > admin-ca-certificate.pem
kubectl get secrets --namespace ilm trusted-certificates -o jsonpath='{.data.ca\.crt}' | base64 --decode
```

When the admin CA is missing, run `helm upgrade` with your values: from 2.21.0 the upgrade adds it back, see [Generated administrator certificate](./upgrading.md#generated-administrator-certificate). When you render the chart without access to the cluster, for example with `helm template`, the chart cannot read the admin CA; add it to `core.trusted.certificates` yourself.

## Upgrade failed - conflict on trusted-certificates

With Helm 4, an upgrade of an installation with `core.registerAdmin.source=generated` can fail with an error that ends in:
```bash
Apply failed with 1 conflict: conflict with "kubectl-patch" using v1: .data.ca.crt
```

After install, the chart's hook adds the internal admin CA to the trusted certificates. A release installed with Helm 4 is applied on the server, and Helm does not overwrite a value that another writer set unless you pass `--force-conflicts`:

- From 2.21.0 the chart renders the admin CA into the list itself, so an upgrade stops only when the trusted certificates or the admin CA changed since the hook set them. Run the upgrade again with `--force-conflicts`; it keeps the admin CA.
- With a chart version before 2.21.0, every upgrade stops, and `--force-conflicts` drops the admin CA. Upgrade to 2.21.0 or later instead.

## Upgrade failed - invalid: spec.selector

When you are upgrading the ILM platform and get an error like:
```bash
UPGRADE FAILED: cannot patch "<deployment-name>" with kind Deployment: Deployment.apps "<deployment-name>" is invalid: spec.selector: Invalid value: {"matchLabels":{"app.kubernetes.io/instance":"<release-name>","app.kubernetes.io/name":"<new-value>"}}: field is immutable
```

The rendered selector value (`app.kubernetes.io/name`) has changed compared to the live Deployment. `spec.selector` is immutable in Kubernetes (see [Kubernetes Deployment - Selectors](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/#selector)), so Helm cannot patch it in place.

The most common triggers are a chart rename, or a change to the chart's `nameOverride` default. The umbrella chart pins `core.nameOverride` and the `nameOverride` of every other component to stable identifiers in its default values — so this error is not expected as long as those defaults are not modified or overridden at install time (for example via `--set core.nameOverride=...`).

Resolution is to delete the affected Deployment and re-run the upgrade — Helm will recreate it:

```bash
kubectl delete deployment <deployment-name> --namespace <your-ilm-namespace>
helm upgrade ...
```

There will be brief downtime while the new pods become ready. ILM is stateless at this layer, so no data is lost.

If you applied the rendered manifest out of band (e.g., `helm template ... | kubectl apply -f -`) instead of running `helm upgrade`, the same applies: delete the affected Deployment with `kubectl delete deployment <deployment-name>` before re-applying the manifest.

## Upgrade failed - ingress host/path conflict

When upgrading with `ingress.enabled: true`, you may get an error like:
```bash
UPGRADE FAILED: failed to create resource: admission webhook "validate.nginx.ingress.kubernetes.io" denied the request: host "<host>" and path "/" is already defined in ingress <namespace>/<old-ingress-name>
```

This happens when the rendered Ingress resource name has changed (so the new and old Ingress would briefly coexist), and the nginx Ingress admission webhook refuses to create the new one because it would duplicate the host and path of the still-existing old one.

Resolution is to delete the old Ingress before re-running the upgrade:

```bash
kubectl delete ingress <old-ingress-name> --namespace <your-ilm-namespace>
helm upgrade ...
```

The umbrella chart pins `core.nameOverride` to a stable identifier in its default values, which keeps the Ingress resource name stable across chart renames — so this error is not expected as long as `core.nameOverride` is not modified or overridden at install time.

If you applied the rendered manifest out of band (e.g., `helm template ... | kubectl apply -f -`) instead of running `helm upgrade`, the same applies: delete the old Ingress with `kubectl delete ingress <old-ingress-name>` before re-applying the manifest.
