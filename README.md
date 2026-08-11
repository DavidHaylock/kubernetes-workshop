# Kubernetes Workshop

## Repository overview

This is a Kubernetes training/workshop repository, not a single application. It contains three independent, differently-staged pieces of content, organized by stage (currently only `stage-1-concepts` exists):

- `workshops/stage-1-concepts/` — hands-on infra: a Makefile-driven local "EKS" (actually k3s under the hood, via a tool called FLOCI) stood up with Terraform, plus a folder of standalone, heavily-commented example Kubernetes manifests used for teaching one concept each.
- `presentations/stage-1-concepts/` — a single self-contained slide-deck HTML file plus companion speaker notes in Markdown.
- `applications/api/` — an early-stage FastAPI service scaffold. It has its own separate, uninitialized git repo (`applications/api/.git`, no commits, no remote) — it is not part of the top-level repo's history and should be treated as an independent project when making commits.

The repository root itself is **not** a git repository. Only `applications/api` is (and even that has no commits yet). Don't assume top-level git operations will work.

`.tool-versions` (asdf-style) pins the expected toolchain: python 3.12.0, kubectl 1.32.0, skaffold 2.23.0, minikube 1.35.0, helm 3.16.2, terraform 1.8.0, awscli 2.13.9, jq 1.7.1.

## The local "EKS" workflow (workshops/stage-1-concepts)

The Makefile in `workshops/stage-1-concepts/` drives a local demo cluster:

- `make run-floci` — starts the FLOCI container (from the sibling `docker-compose.yaml` one level up) which emulates AWS APIs locally on `http://localhost:4566`, backed by a real k3s container.
- `make k8s-apply` — `terraform init` + `apply` against `terraform/`, targeting FLOCI's emulated AWS endpoint (credentials are dummy `test`/`test`, region `us-east-1`, all exported by the Makefile). Then runs `aws eks update-kubeconfig` to write a kubeconfig to `terraform/kubeconfig`.
- `make k8s-status` — shows cluster resources via that kubeconfig, plus the underlying docker container backing the cluster.
- `make k8s-scale-out` / `make k8s-scale-in` — scale the `nginx-demo` Deployment up/down.
- `make k8s-open` — port-forwards `nginx-demo` service to `localhost:8080`.
- `make k8s-destroy` — `terraform destroy` and removes the local kubeconfig.

Terraform layering: `terraform/*.tf` defines the AWS EKS cluster + IAM role + a `kubernetes` provider that authenticates against it via SigV4/STS token exchange (mirroring real `aws eks get-token` behavior), even though it's actually talking to FLOCI's k3s backend. Variables are layered across `envs/shared.tfvars` → `envs/dev/vars.tfvars` → `envs/dev/us-east-1/vars.tfvars` (module_name, environment, region respectively) — all three `-var-file` flags are required together, as wired in the Makefile's `K8S_VAR_FILES`.

## Manifests (workshops/stage-1-concepts/manifests)

Each YAML file under `manifests/` is a standalone teaching example for exactly one Kubernetes concept (Pod, Deployment, StatefulSet, DaemonSet, Service, Ingress, HPA, Job/CronJob, Init Containers, Probes, Resources, ConfigMap/Secret, PersistentVolume, Namespace, Labels/Selectors). They are meant to be read and applied individually, not composed into one stack — each has inline comments explaining the concept, so when editing them preserve that teaching intent (comments are the point, not incidental).

## Presentation (presentations/stage-1-concepts)

`presentation.html` is a single self-contained HTML slide deck (inline CSS, light/dark theme support via `prefers-color-scheme` and `data-theme` attribute overrides — no external assets or build step). `presentation-notes.md` is the speaker-notes companion, keyed to the deck's slide numbers — if slides are added/removed/reordered, the slide numbers and the pacing table in the notes need to stay in sync.

## API service (applications/api)

Minimal FastAPI scaffold, still incomplete: `main.py` references `health_router` and `drift_router` that are not defined or imported anywhere yet. `pyproject.toml` is a bare `uv`-style project file (Python >=3.10, no dependencies declared). Note the `Dockerfile` is inconsistent with the `pyproject.toml`/`uv` setup — it expects a `requirements.txt` and `src/` layout that don't currently exist in this scaffold; reconcile this before relying on the Dockerfile to build successfully.
