# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

ILM Helm Charts repository for the ILM (OmniTrust ILM) certificate/trust lifecycle management platform. Contains the umbrella chart `ilm`, which bundles 25+ Helm charts that are released from their own repositories. Repository: [OmniTrustILM/helm-charts](https://github.com/OmniTrustILM/helm-charts).

## Key Commands

### Linting
```bash
# Lint changed charts (requires chart-testing CLI: https://github.com/helm/chart-testing)
ct lint --target-branch main --check-version-increment=false

# Lint with helm only
helm lint charts/ilm
```

### Dependency Management
```bash
# Update the dependencies of the umbrella chart
./update-all-dependencies.sh

# List every pinned chart with its repository and its latest release
./list-chart-versions.sh
```

### Testing
```bash
# Run chart-testing install tests (requires a running Kubernetes cluster)
ct install --namespace chart-testing --target-branch main

# Template the chart locally for inspection
helm template charts/ilm
```

## Architecture

### Chart Hierarchy
- **`chart-lib`** — Library chart providing shared helpers (image rendering, JDBC/connection string formatting, volume/secret utilities). All charts depend on it. It is released from [helm-common](https://github.com/OmniTrustILM/helm-common), so the charts take it from `oci://hub.omnitrustregistry.com/ilm-helm`.
- **`ilm`** — Umbrella chart that bundles all components. Optional subcharts are toggled via `condition` fields in `Chart.yaml` (e.g., `commonCredentialProvider.enabled`).
- **Individual charts** — Each service/connector/provider has its own chart, which can be installed standalone. They are in the repositories of their components; only `ilm` is in `charts/` here.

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

## Versioning

- **Development:** `X.Y.Z-PATCH-develop` (e.g., `1.6.3-1-develop`) — required for PRs to main from non-release branches
- **Release:** `X.Y.Z-PATCH` (e.g., `1.6.3-1`) — required for PRs from `release*` branches and tag pushes
- `check_pr.yml` enforces the version format on pull requests. `publish_charts.yml` skips the chart when it has the other kind of version: a branch push publishes only `-develop` versions, a tag push only release versions
- `--check-version-increment=false` is used with chart-testing (custom versioning scheme)

## CI/CD

- **PR checks** (`check_pr.yml`) — Runs the render tests and calls the shared `charts-test.yml` of [OmniTrustILM/.github](https://github.com/OmniTrustILM/.github), which checks the version format of the changed charts, lints them and installs them on a KinD cluster. PostgreSQL comes from `tests/compose.yaml`. On a push to `main` only the render tests run, and the SonarCloud analysis (`sonar.yml`) starts after them
- **Chart override.** `ILM_CHART_OVERRIDES=name=/path[,name=/path]` makes the render tests take a dependency from a checkout instead of the registry; `tests/README.md` has the details. A pull request that needs an unpublished change of Core's chart names its pull request in the description, on a line of its own: `Depends-On: OmniTrustILM/core#<number>`. The render job then sets the override itself. Editing the description starts no run, so run the job again after changing the line
- **Upgrade job.** On a pull request the job `Upgrade` of `check_pr.yml` runs `tests/upgrade.py` with Helm 3 and Helm 4 on kind: an upgrade from the last released chart to the chart of the pull request must not recreate an object or change its selector or cluster IP, and an upgrade with a values file in the old layout must be refused with no new revision and no changed object, as must each converted file with a change of `REFUSED_SETTINGS`; `tests/README.md` has the details. After the release of 2.22.0, raise the default of `--from-version` in the script, remove the refusal steps and the conversion, and replace the old-layout file with one in the new layout: 2.22.0 refuses the old layout, so the test then installs and upgrades with the same file
- Some charts use private images, and GitHub gives fork pull requests no registry credentials, so their install fails. Review the whole change first, then test it on a branch of this repository, where it runs with those credentials
- **Publishing** (`publish_charts.yml`) — On push to main or tag; calls the shared `charts-publish.yml` of [OmniTrustILM/.github](https://github.com/OmniTrustILM/.github), which packages, pushes to `oci://hub.omnitrustregistry.com/ilm-helm` and signs with Cosign
- The `ilm` umbrella packages a frozen copy of every subchart, and a change of a chart in another repository does not publish it again. When the subchart was published again with the same `-develop` version, run `Publish Charts` by hand on `main` (`gh workflow run publish_charts.yml --ref main`): it publishes the current `-develop` version of the umbrella again and moves the `0.0.0` tag to it. When the subchart has a new version, the pins are exact, so change `charts/ilm/Chart.yaml` and `Chart.lock` instead; the merge publishes the umbrella

## Release Preparation

The release order and the steps are in the README, section "Release". This is how the workflows behave during a release:

- **Branch name.** `check_pr.yml` takes the expected version format from the head branch: a branch starting with `release` must have a release version, every other branch a `-develop` version. A differently named branch fails the pull request immediately.
- **Pins.** The workflows refuse an umbrella with a release version while `charts/ilm/Chart.yaml` or `Chart.lock` names a `-develop` version. `list-chart-versions.sh` shows the pins of `Chart.yaml` and fails on a `release*` branch while a `-develop` version is left; it does not read `Chart.lock`.
- **Umbrella version.** For a new platform version, `version` and `appVersion` are that version (`2.22.0-develop` → `2.22.0`). When only the chart or its pins change after a release, keep `appVersion` and the counter and drop the suffix (`2.21.0-1-develop` → `2.21.0-1`).
- **Merge, then tag.** The run of `publish_charts.yml` for the merge commit on `main` passes but publishes nothing: it skips a chart without `-develop` and lists it in the job summary. The tag push publishes the chart. It skips a chart that still has a `-develop` version with a warning, so check the run after tagging.

## Development Notes

- Test values for various deployment scenarios are in `charts/ilm/ci/` and `tests/values/`
- A value of a component, its default or its template is changed in the repository of that component, not here. The values of Core are in [core](https://github.com/OmniTrustILM/core), `deploy/charts/core`
- The certificates in `dummy-certificates/` are for demos and tests. Core's chart contains the CA and the administrator certificate and uses them only with `core.demo.enabled: true`, so a values file in `ci/` or `tests/values/` needs this switch or its own certificates
- Every chart except `ilm` is released from its own repository. The comment above each dependency in `charts/ilm/Chart.yaml` names it, and `list-chart-versions.sh` reads it from there, so keep the form of the comment. Never add the folder of another chart here: the publish workflow would push a second, competing version and move its `0.0.0` tag. `tests/test_chart_folders.py` refuses it
- To add a subchart, release it from its own repository, then add a dependency entry with that comment in `charts/ilm/Chart.yaml`
- The umbrella pins each subchart to an exact version. After changing a pin, run `./update-all-dependencies.sh` and commit `Chart.lock`; otherwise the workflow fails because the lock file is out of sync
- `messaging-rabbitmq` is a dependency of `scheduler-service` and `provisioning-rabbitmq` as well as of the umbrella, so a new version of it means a new version of both charts in their repositories and three new pins in `charts/ilm/Chart.yaml`
- **Moved values.** `charts/ilm/moved-keys.yaml` lists every value that moved, was removed, has to be equal in two places or lost its default. The schema (moved and removed keys only), the template check (`templates/_validate.tpl`) and the converter `charts/ilm/migrate-values.py` all come from it, so list a key there only
- `charts/ilm/values.schema.json` is generated and never edited by hand. Run `python3 tests/values_schema.py` after changing a top-level key of `values.yaml`, a dependency in `Chart.yaml` (added, removed or renamed) or `moved-keys.yaml`
- Each further key change of 2.22.0 adds its rows to `moved-keys.yaml`, a case to `tests/test_migrate_values.py`, an entry to `ALLOWED_CHANGES` in `tests/test_core_chart_move.py` where the rendered objects change, and its keys to the table and the text of "Changed values" in `charts/ilm/docs/upgrading.md`
