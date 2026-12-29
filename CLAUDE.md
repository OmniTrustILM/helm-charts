# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

ILM Helm Charts repository for the ILM (OmniTrust ILM) certificate/trust lifecycle management platform. Contains the umbrella chart `ilm`, which bundles 25+ Helm charts; all but `utils-service` are released from their own repositories. Repository: [OmniTrustILM/helm-charts](https://github.com/OmniTrustILM/helm-charts).

## Key Commands

### Linting
```bash
# Lint changed charts (requires chart-testing CLI: https://github.com/helm/chart-testing)
ct lint --target-branch main --check-version-increment=false

# Lint a specific chart with helm
helm lint charts/<chart-name>
```

### Dependency Management
```bash
# Update all chart dependencies (order matters: umbrella last)
./update-all-dependencies.sh

# Update a single chart's dependencies
helm dependency update charts/<chart-name> --skip-refresh
```

### Testing
```bash
# Run chart-testing install tests (requires a running Kubernetes cluster)
ct install --namespace chart-testing --target-branch main

# Template a chart locally for inspection
helm template charts/<chart-name>
```

## Architecture

### Chart Hierarchy
- **`chart-lib`** — Library chart providing shared helpers (image rendering, JDBC/connection string formatting, volume/secret utilities). All charts depend on it. It is released from [helm-common](https://github.com/OmniTrustILM/helm-common), so the charts take it from `oci://hub.omnitrustregistry.com/ilm-helm`.
- **`ilm`** — Umbrella chart that bundles all components. Optional subcharts are toggled via `condition` fields in `Chart.yaml` (e.g., `commonCredentialProvider.enabled`).
- **Individual charts** — Each service/connector/provider has its own chart, which can be installed standalone. Only `utils-service` is in `charts/` here; the others are in the repositories of their components.

### Dependency Order
`utils-service` → `ilm` umbrella (last). The other subcharts come from the registry. This order is enforced in `update-all-dependencies.sh` and the publish workflow.

### Library Helpers (chart-lib)
All charts use helpers from `charts/chart-lib/templates/` in `helm-common`, whose README lists them all:
- `_images.yaml` — `chart-lib.images.image` for image references, `chart-lib.images.pullSecrets` for pull secrets
- `_util.yaml` — `chart-lib.util.merge` for YAML merging, `chart-lib.util.format.jdbcUrl` / `chart-lib.util.format.netUrl` for DB connection strings
- `_volumes.yaml`, `_secrets.yaml`, `_persistence.yaml`, `_customizations.yaml`, `_tplvalues.yaml`, `_trusted-certificates-secret.yaml`

### Global Values Pattern
The umbrella chart cascades configuration to all subcharts via `global.*` values:
- `global.database.*` — PostgreSQL connection (host, port, name, credentials, pgBouncer toggle)
- `global.messaging.*` — RabbitMQ configuration (internal/external)
- `global.valkey.*` — Valkey/session caching (required when `replicaCount >= 2`)
- `global.keycloak.*` — Optional OIDC authentication
- `global.trusted.certificates` — CA certificate bundle
- `global.image.*` — Registry and pull secrets

Individual charts merge global and local values using `pluck` (e.g., `pluck "host" $.Values.global.database $.Values.database | compact | first`).

### Chart Template Pattern
Each application chart follows a consistent structure:
```
charts/<name>/
  Chart.yaml          # Depends on chart-lib
  values.yaml
  templates/
    _helpers.tpl       # Chart-specific helpers wrapping chart-lib
    <name>-deployment.yaml
    <name>-service.yaml
    <name>-secret.yaml
    trusted-certificates-secret.yaml
    rbac/
    tests/
```

## Versioning

- **Development:** `X.Y.Z-PATCH-develop` (e.g., `1.6.3-1-develop`) — required for PRs to main from non-release branches
- **Release:** `X.Y.Z-PATCH` (e.g., `1.6.3-1`) — required for PRs from `release*` branches and tag pushes
- `check_pr.yml` enforces the version format on pull requests, for the umbrella too when only another chart changed. `publish_charts.yml` skips a chart with the other kind of version: a branch push publishes only `-develop` versions, a tag push only release versions
- `--check-version-increment=false` is used with chart-testing (custom versioning scheme)

## CI/CD

- **PR checks** (`check_pr.yml`) — Runs the render tests and calls the shared `charts-test.yml` of [OmniTrustILM/.github](https://github.com/OmniTrustILM/.github), which checks the version format of the changed charts, lints them and installs them on a KinD cluster. PostgreSQL comes from `tests/compose.yaml`
- Some charts use private images, and GitHub gives fork pull requests no registry credentials, so their install fails. Review the whole change first, then test it on a branch of this repository, where it runs with those credentials
- **Publishing** (`publish_charts.yml`) — On push to main or tag; calls the shared `charts-publish.yml` of [OmniTrustILM/.github](https://github.com/OmniTrustILM/.github), which packages, pushes to `oci://hub.omnitrustregistry.com/ilm-helm` and signs with Cosign
- Charts are published in dependency order: the umbrella last
- The `ilm` umbrella packages a frozen copy of every subchart, so a change to *any* chart also triggers the umbrella — even when `charts/ilm`'s own files are untouched. Both workflows handle this case through the `umbrella-chart` input: `check_pr.yml` lints and installs the umbrella as well, and `publish_charts.yml` repackages and republishes it when its version fits the push (see Versioning). This keeps the deployed umbrella artifact in sync with its subcharts (it would otherwise embed the pre-change copy)

## Release Preparation

Charts are released in this order, each only when it changed: `chart-lib` in `helm-common`, then `messaging-rabbitmq` in its repository, then the other charts in their own repositories, then the charts here.

Cutting a platform release (e.g. `2.19.0`) means moving every chart off its development version. The steps below reflect how the workflows behave, not just convention.

1. **Branch from `main` as `release/X.Y.Z`.** `check_pr.yml` keys its version gate off the head branch name: a branch starting with `release` must have *no* `-develop` in any changed chart or the umbrella, every other branch must have `-develop` in *all* of them. A differently named branch fails the PR immediately.
2. **Look up each component's latest release** with `gh api repos/OmniTrustILM/<repo>/releases/latest`. The chart repo names do not always match the component repo names: `auth-service` → `auth`, `scheduler-service` → `scheduler`, `keycloak-internal` → `keycloak-optimized`, `fe-administrator` → `fe-administrator`, and the umbrella's own image → `core`.
3. **Apply the two chart-version rules.** When a chart's `appVersion` advances, its `version` becomes the plain new appVersion and the `-PATCH` counter is dropped (`1.6.3-2` → `1.7.0`). When only chart content changed, keep the counter and strip the suffix (`1.0.2-4-develop` → `1.0.2-4`). A chart being released for the first time drops the counter too (`1.0.0-1-develop` → `1.0.0`).
4. **Keep `appVersion`, `values.yaml` `image.tag`, and the `image.tag` row in `README.md` in sync.** They drift easily — `scheduler-service` shipped 2.18.0 with `appVersion: 1.1.1` and `tag: 1.1.0`. The umbrella's core tag lives in `charts/ilm/values.yaml` and is documented in `charts/ilm/docs/configurable-parameters.md`.
5. **Touch only charts that actually change.** A tag publishes every chart with a release version that changed since the previous tag, and the umbrella with them; such a chart is re-packaged and pushed at whatever version its `Chart.yaml` names. Editing an unchanged chart — even only its `Chart.lock` — makes the workflow push a version that is already in the registry. Charts with no commits since the previous release tag should be left byte-identical. Confirm with `git log <previous-release-commit>..HEAD -- charts/<name>`.
6. **Move the dependencies from other repositories to released versions.** `api-gateway-kong`, `auth-opa-policies`, `auth-service` (released from `auth`), `common-credential-provider`, `cryptosense-discovery-provider`, `ct-logs-discovery-provider`, `email-notification-provider`, `external-authority-provider`, `fe-administrator`, `hashicorp-vault-connector`, `keycloak-internal` (released from `keycloak-optimized`), `keystore-entity-provider`, `mcp-server`, `messaging-rabbitmq`, `network-discovery-provider` (released from `ip-discovery-provider`), `otpki-connector`, `pg-bouncer`, `provisioning-rabbitmq`, `pyadcs-connector`, `scheduler-service` (released from `scheduler`), `software-cryptography-provider`, `timestamp-formatting-connector`, `webhook-notification-provider` and `x509-compliance-provider` come from the registry, so the workflows' version checks do not see them. Their charts and images must be released first; then pin the released chart versions in `charts/ilm/Chart.yaml`. `scheduler-service` and `provisioning-rabbitmq` pin `messaging-rabbitmq` in their own repositories, so it is released before them. The same holds for `chart-lib`, which every `Chart.yaml` pins: a new library version is a change of every chart that takes it. A chart from another repository has to depend on `chart-lib` too.
7. **Sync the umbrella and regenerate the locks**, then verify with `ct lint --target-branch main --check-version-increment=false` and by rendering the umbrella against each file in `charts/ilm/ci/`.
8. **Merge, then tag.** The run of `publish_charts.yml` for the merge commit on `main` passes but publishes none of the released charts: it skips every chart without `-develop` and lists it in the job summary. The actual publish happens on the subsequent `X.Y.Z` tag push, which skips charts that still have a `-develop` version with a warning, so check the run after tagging.

## Development Notes

- Dependencies on charts of this repository use `repository: file://../<chart-name>` for local development (commented-out OCI references show production registry)
- Test values for various deployment scenarios are in `for-testing/` and `charts/ilm/ci/`
- Dummy certificates in `dummy-certificates/` are included by default for dev/testing
- `api-gateway-kong`, `auth-opa-policies`, `auth-service`, `chart-lib`, `common-credential-provider`, `cryptosense-discovery-provider`, `ct-logs-discovery-provider`, `email-notification-provider`, `external-authority-provider`, `fe-administrator`, `hashicorp-vault-connector`, `keycloak-internal`, `keystore-entity-provider`, `mcp-server`, `messaging-rabbitmq`, `network-discovery-provider`, `otpki-connector`, `pg-bouncer`, `provisioning-rabbitmq`, `pyadcs-connector`, `scheduler-service`, `software-cryptography-provider`, `timestamp-formatting-connector`, `webhook-notification-provider` and `x509-compliance-provider` are released from their own repositories, so the charts take them from `oci://hub.omnitrustregistry.com/ilm-helm`. Never add a chart folder with one of these names here: the publish workflow would push a second, competing version and move its `0.0.0` tag. The same holds for `ejbca-ng-connector`, which the umbrella does not contain
- When adding a new chart, add it to `update-all-dependencies.sh` and if it's a subchart of the umbrella, add a dependency entry in `charts/ilm/Chart.yaml`
- When bumping a subchart's `version`, also bump its matching dependency `version:` in `charts/ilm/Chart.yaml` (the umbrella pins each subchart to an exact version) and run `helm dependency update charts/ilm`. The pull request checks resolve the umbrella's dependencies on any chart change, so a mismatch fails the workflow with a cryptic `can't get a valid version for dependency` error. A version bump also puts `charts/ilm` directly in the changed set.
- `messaging-rabbitmq` is a dependency of `scheduler-service` and `provisioning-rabbitmq` as well as of the umbrella, so bumping it means a new version of both charts in their repositories and three new pins in `charts/ilm/Chart.yaml`
- The logging env var in each deployment template has to name the Java package of the chart's pinned `appVersion`, otherwise `logging.level` silently has no effect. The charts of ILM's own Java components here set `LOGGING_LEVEL_COM_OTILM`.
