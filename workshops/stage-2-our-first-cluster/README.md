# Stage 2 — Our First Cluster

## What this stage is for

`stage-1-concepts` teaches Kubernetes objects in isolation: one heavily-commented
manifest per concept, applied against a disposable local "EKS" (FLOCI + Terraform + k3s).
Nobody operates anything for more than a few minutes.

This stage is different. We stand up a real local cluster (minikube) and run one small
real application on it — a FastAPI weather service backed by a Redis cache, plus a
CronJob that calls that same service and renders a PDF — and then spend most of the
time *operating* it: breaking it on purpose, watching Kubernetes heal it, rolling out
changes, and diagnosing failures the way you actually would in the real world. The goal
isn't "can you write a Deployment YAML," it's "do you trust what happens when a pod
dies, a rollout stalls, or a dependency goes down."

Everything here is driven by the `Makefile` in this directory — you shouldn't need to
remember raw `kubectl`/`minikube` invocations to get through the workshop, though you
should understand what each target is doing under the hood (the demo targets print the
commands they run for exactly this reason).

## What we're running

```
                        ┌──────────────────┐
  browser/curl  ──────▶ │  Ingress (nginx)  │
                        └─────────┬────────┘
                                  │ Host: api.andage.local
                                  ▼
                        ┌──────────────────┐        ┌─────────────────┐
                        │   api Service    │───────▶│   api Deployment │
                        │  (ClusterIP :80) │        │  (FastAPI, :8000)│
                        └──────────────────┘        └────────┬─────────┘
                                                              │
                                        ┌─────────────────────┼─────────────────────┐
                                        ▼                                           ▼
                              ┌──────────────────┐                     ┌──────────────────────┐
                              │  redis Service    │◀────cache-aside────│  Open-Meteo (public,  │
                              │  (ClusterIP :6379)│    GET/SET, 5m TTL │  no auth, 3rd party)  │
                              └────────┬──────────┘                     └──────────────────────┘
                                       ▼
                              ┌──────────────────┐
                              │  redis Deployment │
                              │  (maxmemory 2mb,  │
                              │   allkeys-lru)     │
                              └──────────────────┘

                        ┌───────────────────────┐
                        │ weather-report CronJob │──────▶ api Service (same as above)
                        │  (Python, renders PDF) │
                        └───────────┬────────────┘
                                    ▼
                        ┌───────────────────────┐  make report-fetch   ┌──────────────────┐
                        │   report-output PVC    │╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌▶│ your Mac           │
                        │  (survives the Job pod)│                     │ (./reports/*.pdf) │
                        └───────────────────────┘                     └──────────────────┘
```

- **`api`** — FastAPI weather service (`applications/api/main.py`). Serves `/health`,
  `/ready`, `/locations`, `/weather/{location}`, and `/`. `/weather/{location}` checks
  Redis before calling the third-party Open-Meteo API, and caches the result for 5
  minutes (`CACHE_TTL_SECONDS`). If Redis is unreachable the endpoint still works —
  it just always fetches live and marks the response `"cache": "unavailable"`.
- **`redis`** — pure cache, no persistence (`--save "" --appendonly no`), capped at
  2MB with `allkeys-lru` eviction.
- **`weather-report`** CronJob (`applications/report/main.py`) — calls the api Service
  (`GET /locations`, then `GET /weather/{location}` per location) and renders a
  timestamped PDF with `fpdf2`. A location that fails renders as `unavailable - <reason>`
  and the report continues; only a total failure (or `/locations` itself failing) fails
  the Job. Writes to the `report-output` PVC, not the pod filesystem, so the PDF
  survives the Job pod being reaped by `ttlSecondsAfterFinished`.
- **`report-output`** — a `PersistentVolumeClaim`, the only stateful object in this
  stage. Pull its contents to your Mac with `make report-fetch` (see Makefile targets
  below); `concurrencyPolicy: Forbid` on the CronJob is what keeps it to one writer at a
  time.
- Config is injected via `ConfigMap`s (`api-config`, `report-config`) mounted as env
  vars — not baked into the image — so you can change behavior without a rebuild (see
  the ConfigMap demo below for the one catch: env vars only apply on pod restart).

## Prerequisites

Toolchain is asdf-pinned at the repo root (`.tool-versions`). You need at minimum:

| Tool | Version (see `.tool-versions`) | Why |
|---|---|---|
| Docker Desktop | — | container runtime for minikube's `docker` driver |
| minikube | 1.35.0 | the local cluster |
| kubectl | 1.32.0 | talking to it |
| jq | 1.7.1 | demo output is easier to read with it; not required |
| watch | — | `make status` uses it to auto-refresh; not asdf-pinned, `brew install watch` |

If you use asdf: `asdf install` from the repo root picks up everything pinned. If not,
install Docker Desktop, minikube, and kubectl however you normally would, matching those
versions where it matters (kubectl within a version or two of the cluster is fine).

No AWS account, Terraform, or cloud credentials needed for this stage — the
`AWS_*`/`AWS_ENDPOINT_URL` exports in the Makefile are leftover plumbing shared with
`stage-1-concepts`' Makefile convention and aren't exercised by anything here.

## Quickstart

```bash
cd workshops/stage-2-our-first-cluster

make start-cluster      # minikube up, ingress addon enabled, namespace created
make api-deploy         # builds the api image, loads it into the node, deploys
                         # redis + the api ConfigMap/Deployment/Service/Ingress
make cronjob-deploy     # builds the report image, loads it, deploys the report PVC/
                         # ConfigMap and the weather-report CronJob

make api-port-forward   # in a separate terminal — leave it running
curl http://localhost:8000/weather/london

make report-demo        # fires the report Job now, waits, pulls the PDFs to ./reports/
open reports/
```

> **Heads up:** `api-port-forward` pins to whichever pod is running the moment it
> starts — it doesn't follow the Service across a rollout. Any demo that terminates
> the old pod (Step 3, `demo-fix-probe` in Step 4, and Step 7's `demo-configmap-apply`/
> `-reset`) drops it with `error: lost connection to pod` in that terminal. Ctrl+C and
> re-run `make api-port-forward` before Step 8's cache demos, which need it running.

`make status` any time to see cluster/pod health. `make stop` to shut the cluster down
without destroying it (state persists); there's no `destroy`/`delete` target on purpose —
ask before reaching for `minikube delete`, it wipes everything.

## Repo layout

```
manifests/
  api-configmap.yaml      # APP_ENV, WEATHER_API_TIMEOUT_SECONDS, REDIS_HOST, REDIS_PORT, CACHE_TTL_SECONDS
  api-deployment.yaml     # FastAPI weather service — see "hardening" below
  api-service.yaml        # ClusterIP :80 -> pod :8000
  api-ingress.yaml        # host api.andage.local -> api Service
  redis-configmap.yaml    # mounted redis.conf: maxmemory 2mb, allkeys-lru
  redis-deployment.yaml   # Redis cache — no persistence
  redis-service.yaml      # ClusterIP :6379
  cronjob.yaml            # weather-report CronJob — calls api, renders a PDF, writes to the PVC
  report-pvc.yaml          # report-output PVC, 100Mi RWO — the only stateful object in this stage
  report-configmap.yaml    # API_BASE_URL, REPORT_OUTPUT_DIR, REPORT_TITLE, REPORT_RETENTION_COUNT, ...
  report-reader-pod.yaml   # short-lived pod `make report-fetch` uses to pull PDFs off the PVC
Makefile                  # everything below is a `make <target>`
```

**Adding a new manifest?** Drop it in `manifests/`, add it to the relevant `kubectl
apply -f ...` line in the Makefile (`api-deploy`, `redis-deploy`, or `cronjob-deploy`),
and add a row to the table above. Keep resources non-namespaced in the YAML itself
(no `namespace:` field) — everything is applied with `-n $(NAMESPACE)` from the
Makefile so the same files work under any namespace/profile override.

## Makefile targets

Targets that appear in the [suggested workshop order](#suggested-workshop-order) below
are tagged with their step number (matching the `[Step N]` comments in the Makefile
itself) so the two stay easy to cross-reference.

**Cluster lifecycle**
| Target | Step | Does |
|---|---|---|
| `make start-cluster` | 1 | Starts minikube (`docker` driver), enables the `ingress` addon, creates the namespace, sets it as the context default |
| `make tunnel` | — | `minikube tunnel` — needed to reach Ingress/LoadBalancer services from macOS; needs sudo, run in its own terminal |
| `make stop` | — | Stops the cluster (non-destructive) |
| `make status` | 1 | Cluster/node/pod health |

**Build & deploy**
| Target | Step | Does |
|---|---|---|
| `make api-build` | — | `docker build` the api image only |
| `make api-image-load` | — | Build + load into the minikube node (handles a real minikube quirk — see Gotchas) |
| `make redis-deploy` | — | Apply Redis's ConfigMap/Deployment/Service |
| `make api-deploy` | 1 | Build, load, deploy Redis, deploy the api, force a rollout restart |
| `make report-build` | — | `docker build` the report image only |
| `make report-image-load` | — | Build + load into the minikube node (same tarball workaround as `api-image-load`) |
| `make cronjob-deploy` | 1 | Build/load the report image, apply the report PVC/ConfigMap and the CronJob |
| `make api-port-forward` | 1 | `localhost:8000` → `svc/api` (own terminal — pinned to one pod, drops on any rollout; re-run after Steps 3/4/7) |
| `make api-push` | — | Tag + push to the configured registry mirror — not exercised in this workshop's local flow, present for a future non-local path |

**Reports** — the CronJob's payload, retrievable on demand:

| Target | Step | Does |
|---|---|---|
| `make report-run-now` | 6b | Fires a Job immediately from the CronJob (`kubectl create job --from=cronjob/...`), waits for it to finish, prints its logs |
| `make report-fetch` | 6a/6b | Spins up a short-lived reader pod, tars the PVC's contents into `./reports/`, deletes the pod, opens the folder |
| `make report-demo` | 6b | `report-run-now` + `report-fetch` — the one-command workshop path |
| `make report-purge` | — | Deletes all PDFs from the PVC, for a clean re-demo |
| `make report-clean` | — | `rm -rf ./reports` locally |

**Hands-on demos** — each is safe to re-run, non-destructive to manifests (they `kubectl
patch`/`scale` live objects, never edit YAML), and self-resetting via a paired
`*-reset`/`*-fix-*` target:

| Concept | Step | Run this | Then this |
|---|---|---|---|
| Self-healing | 2 | `make demo-self-heal` | (nothing — watch it recreate) |
| Zero-downtime rollout | 3 | edit `main.py`, then `make demo-rolling-update` | — |
| Diagnosing a stuck rollout | 4 | `make demo-break-probe` | `make demo-fix-probe` |
| Ingress routing | 5 | `make demo-ingress` (own terminal) | `curl -H 'Host: api.andage.local' http://localhost:8888/health` |
| CronJob scheduling | 6a | `make demo-cronjob` | `make report-fetch`, then `make demo-cronjob-reset` |
| Config injection & restart semantics | 7 | `make demo-configmap` | `make demo-configmap-apply`, then `make demo-configmap-reset` |
| Cache hit/miss | 8 | `make demo-cache` (needs `api-port-forward` running) | — |
| Graceful degradation | 8 | `make demo-cache-outage` (needs `api-port-forward` running) | `make demo-cache-outage-reset` |

## Suggested workshop order

1. `make start-cluster` → `make api-deploy` → `make cronjob-deploy`. Confirm with
   `make status` and a `curl` through `api-port-forward`.
2. **Self-healing** — `make demo-self-heal`. The point: nobody restarts pods by hand;
   the ReplicaSet controller reconciles desired vs. actual state continuously.
3. **Rolling updates** — change something visible in `main.py`, `make
   demo-rolling-update`, watch `maxSurge:1/maxUnavailable:0` keep it at zero downtime.
4. **Breaking it on purpose** — `make demo-break-probe`, then actually use `kubectl
   describe pod` / `kubectl logs` before running `demo-fix-probe`. This is the skill
   most workshops skip.
5. **Ingress** — `make demo-ingress`, see the same app reachable by hostname through
   the same L7 routing a real ingress would use.
6. **CronJob**, in two parts:
   - **6a. Scheduling** — `make demo-cronjob`, watch a Job get scheduled with nobody
     running `kubectl create job`, then `make report-fetch` to pull down that
     scheduled run's PDF, then `make demo-cronjob-reset`.
   - **6b. The payload** — `make report-demo` (or `report-run-now` + `report-fetch`
     split out), open the PDF, see the four locations reported. Then
     `kubectl scale deployment/api --replicas=0` followed by `make report-run-now` to
     watch it fail cleanly and retry (`backoffLimit`), then scale the api back to 1.
7. **Config** — `make demo-configmap`, then discover the value *hasn't* changed yet,
   then `demo-configmap-apply`. The point: ConfigMap env vars are read once at
   container start, not hot-reloaded.
8. **Caching & graceful degradation** — `make demo-cache` (hit/miss), then
   `make demo-cache-outage` (kill Redis, prove the api still works). This is the
   requirement the Redis integration was actually built against: a cache is an
   optimization, not a dependency — if it's down, the app degrades, it doesn't fail.

## Hardening baked into the manifests

`api-deployment.yaml`, `redis-deployment.yaml`, and `cronjob.yaml` all run as non-root
with `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, and
`capabilities.drop: [ALL]`, with `automountServiceAccountToken: false` (none of them
talk to the Kubernetes API). If you add a new workload, match this pattern rather than
starting from a bare Deployment/Job — it's the reason `readOnlyRootFilesystem` needed an
explicit `emptyDir` at `/tmp` (api, report) and at `/data` (redis, even with persistence
disabled). The report container also needs `fsGroup: 1000` (with
`fsGroupChangePolicy: OnRootMismatch`) on the pod's `securityContext` — that's what lets
a non-root process actually write to the `report-output` PVC; the `api`/`redis` pods
don't need it because they only ever write to `emptyDir`, which is already owned by the
container's own uid.

## Known gotchas (learned the hard way, now handled by the Makefile)

- **`minikube image load api:latest` can silently keep a stale image.** Loading by
  `name:tag` reference doesn't always refresh the node's cached digest, even with
  `--overwrite=true`. `api-image-load` works around this by going through a tarball
  (`docker save` → `minikube image load <tar>`), which reliably picks up a new build.
- **`kubectl apply` alone won't restart pods after a rebuild.** The image tag never
  changes (`api:latest`), so from the Deployment spec's point of view nothing changed —
  no rollout is triggered even though the node has a new image loaded.
  `api-deploy` and `demo-rolling-update` both explicitly `kubectl rollout restart`
  for this reason. If you add a new `*-deploy` target for an image that rebuilds under
  a static tag, do the same.
- **Ingress needs `minikube tunnel` on macOS with the docker driver.** `minikube ip`
  returns an address inside Docker Desktop's VM, not reachable from the host directly.
  `make demo-ingress` sidesteps this with a port-forward straight to the ingress
  controller for demo purposes; for a real hostname in a browser you still need
  `make tunnel` (sudo, own terminal) plus a `/etc/hosts` entry for `api.andage.local`.
- **The CronJob's `metadata.name` is `weather-report`.** It used to be `andage-dev`
  (same string as `$(NAMESPACE)`, coincidentally, which was confusing) — `cronjob-deploy`
  does a one-time `kubectl delete cronjob andage-dev --ignore-not-found` so the old
  object doesn't linger on a cluster that predates the rename. The `CRONJOB_NAME`
  Makefile variable and the manifest's `metadata.name` aren't derived from each other —
  if you rename the CronJob again, update both.
- **You cannot `kubectl cp`/`kubectl exec` out of a completed Job pod.** A Job's pod is
  `Completed`/`Terminated` once it's done, and `kubectl cp`/`exec` need a *running*
  container (`cannot exec in a stopped state`). This is exactly why the PDF goes to the
  `report-output` PVC instead of just the pod filesystem, and why `report-fetch` spins
  up a separate short-lived reader pod rather than trying to reach into the Job's own
  pod.
- **CronJobs have no `rollout restart`.** Unlike the `api` Deployment, there's nothing to
  restart on a CronJob — a rebuilt `report:latest` is picked up automatically by the
  *next* Job pod via `imagePullPolicy: IfNotPresent`. Run `make report-image-load` then
  `make report-run-now` to see a change immediately instead of waiting for the schedule.
- **`api-port-forward` drops silently after a rollout.** `kubectl port-forward svc/api`
  resolves to one specific pod when it starts and doesn't follow the Service — once
  that pod terminates (Step 3, `demo-fix-probe`, `demo-configmap-apply`/`-reset`), the
  forward dies with `error: lost connection to pod` in its own terminal. Easy to miss
  if you're not watching that window; the symptom elsewhere is a curl that hangs or
  returns nothing. Ctrl+C and re-run `make api-port-forward`.
- **PDFs survive `ttlSecondsAfterFinished`** because they live on the PVC, not in the
  pod — that's the point. The flip side: they accumulate across runs.
  `REPORT_RETENTION_COUNT` (default 10) prunes to the newest N on every run, and
  `make report-purge` clears the volume entirely for a clean re-demo.

## Bonus exercise: write your own Deployment (optional)

Everything above hands you working manifests. This one doesn't — the point of this
stage is operating a cluster, not authoring YAML, but writing one from scratch once is
worth doing so the provided manifests stop looking like magic. Not part of the
suggested workshop order; do it whenever, on your own.

**Task:** write `manifests/whoami-deployment.yaml` from scratch — no starting template
— that satisfies:

- A `Deployment` named `whoami` with 2 replicas
- Container image `traefik/whoami:v1.10`, listening on container port `80`
- Pod labels include `app: whoami` (matches the label convention `api`/`redis` use, so
  `kubectl get pods -l app=whoami` works)
- Liveness and readiness probes against `/` on port `80`
- CPU/memory `requests` and `limits` (pick sane small values — this is a single static
  binary, it needs almost nothing)
- The same hardening pattern as every other workload in this stage — see
  [Hardening baked into the manifests](#hardening-baked-into-the-manifests) above:
  run as non-root, `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`,
  `capabilities.drop: [ALL]`, `automountServiceAccountToken: false`

**Apply and verify it yourself** — this isn't wired into the Makefile on purpose:

```bash
kubectl apply -n $(NAMESPACE) -f manifests/whoami-deployment.yaml
kubectl get pods -n $(NAMESPACE) -l app=whoami -w   # Ctrl+C once both are Running/Ready

kubectl port-forward -n $(NAMESPACE) deploy/whoami 8080:80   # separate terminal
curl localhost:8080   # whoami echoes back its hostname, IP, and your request headers
```

If a pod won't go Ready, that's the exercise working as intended — use the same
diagnosis skills from the probe-breaking demo (`kubectl describe pod`, `kubectl logs`)
rather than loosening the manifest until it passes.

**Clean up when you're done** (nothing else in this stage depends on it):

```bash
kubectl delete -n $(NAMESPACE) -f manifests/whoami-deployment.yaml
```
