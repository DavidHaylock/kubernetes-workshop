CLUSTER_NAME ?= our-first-cluster
MINIKUBE_MEMORY ?= 4096
MINIKUBE_CPUS ?= 4
APP_NAME ?= app
NAMESPACE ?= our-first-cluster-dev
HELM_CHART_PATH = _k8s/charts/$(APP_NAME)

GREEN := \033[0;32m
RED := \033[0;31m
YELLOW := \033[0;33m
NC := \033[0m

INFO := printf "$(GREEN)✓$(NC) %s\n"
WARN := printf "$(YELLOW)⚠$(NC) %s\n"
ERROR := printf "$(RED)✗$(NC) %s\n"

# Export variables for use in all targets
export AWS_ENDPOINT_URL = http://localhost:4566
export AWS_ACCESS_KEY_ID = test
export AWS_SECRET_ACCESS_KEY = test
export AWS_DEFAULT_REGION = us-east-1

start-cluster: ### [Step 1] Start minikube cluster
	$(INFO) "Starting minikube cluster..."
	minikube start --driver=docker \
		--memory=$(MINIKUBE_MEMORY) \
		--cpus=$(MINIKUBE_CPUS) \
		--profile=$(CLUSTER_NAME) \
		--kubernetes-version=v1.32.0
	$(INFO) "Waiting for cluster API server to be ready..."
	kubectl wait --for=condition=ready node --all --timeout=300s 2>/dev/null || true
	@sleep 5
	$(INFO) "Enabling ingress addon..."
	minikube addons enable ingress --profile=$(CLUSTER_NAME)
	$(INFO) "Waiting for ingress controller to be ready..."
	kubectl wait --for=condition=ready pod -l app.kubernetes.io/component=controller,app.kubernetes.io/name=ingress-nginx -n ingress-nginx --timeout=300s 2>/dev/null || true
	kubectl create namespace $(NAMESPACE) || true
	kubectl config set-context $(CLUSTER_NAME) --namespace=$(NAMESPACE)
	$(INFO) "Cluster is ready"
	$(WARN) "Run 'make tunnel' in a separate terminal to reach ingress/LoadBalancer services from your Mac"

tunnel: ### Route macOS to minikube's LoadBalancer/ingress (needs sudo, keep running in a separate terminal)
	$(INFO) "Starting minikube tunnel (requires sudo, leave this running)..."
	minikube tunnel --profile=$(CLUSTER_NAME)

stop: ### Stop minikube cluster
	$(INFO) "Stopping minikube cluster..."
	minikube stop --profile=$(CLUSTER_NAME)

delete: ### Delete minikube cluster
	$(INFO) "Delete minikube cluster..."
	minikube delete --profile=$(CLUSTER_NAME)

status: ### [Step 1] Watch cluster status, refreshing every 2s (Ctrl+C to stop)
	@CLUSTER_NAME=$(CLUSTER_NAME) NAMESPACE=$(NAMESPACE) watch -n 2 -c ./scripts/status.sh

API_DIR := ../../applications/api
API_IMAGE := api:latest

ECR_REPO := api
API_ECR_IMAGE := $(ECR_REPO):latest

REPORT_DIR        := ../../applications/report
REPORT_IMAGE      := report:latest
REPORTS_LOCAL_DIR ?= reports
REPORT_JOB_NAME   ?= weather-report-manual

api-build:
	@$(INFO) "Building $(API_IMAGE) from $(API_DIR)"
	@docker build -t $(API_IMAGE) $(API_DIR)
	@$(INFO) "Built $(API_IMAGE)"

api-push: api-build
	@$(INFO) "Pushing $(API_ECR_IMAGE)"
	@docker tag $(API_IMAGE) $(API_ECR_IMAGE)
	@docker push $(API_ECR_IMAGE)
	@$(INFO) "Pushed $(API_ECR_IMAGE) (visible to the cluster via the containerd registry mirror)"

API_LOCAL_PORT ?= 8000

api-port-forward: ### [Step 1] Forward localhost:$(API_LOCAL_PORT) to the api Service (keep running in a separate terminal)
	$(INFO) "Forwarding localhost:$(API_LOCAL_PORT) -> svc/api:80 (Ctrl+C to stop)..."
	kubectl port-forward -n $(NAMESPACE) svc/api $(API_LOCAL_PORT):80

MANIFESTS_DIR := manifests
API_IMAGE_TAR := /tmp/api-image.tar
REPORT_IMAGE_TAR := /tmp/report-image.tar

api-image-load: api-build ### Build the api image and load it into the minikube node
	@$(INFO) "Loading $(API_IMAGE) into minikube (profile=$(CLUSTER_NAME))..."
	@# Loading by image:tag reference can silently keep a stale cached digest even
	@# with --overwrite=true; going via a tarball reliably picks up the new build.
	@docker save $(API_IMAGE) -o $(API_IMAGE_TAR)
	@minikube image load $(API_IMAGE_TAR) --profile=$(CLUSTER_NAME) --overwrite=true
	@rm -f $(API_IMAGE_TAR)
	@$(INFO) "Loaded $(API_IMAGE) into the cluster"

report-build:
	@$(INFO) "Building $(REPORT_IMAGE) from $(REPORT_DIR)"
	@docker build -t $(REPORT_IMAGE) $(REPORT_DIR)
	@$(INFO) "Built $(REPORT_IMAGE)"

report-image-load: report-build ### Build the report image and load it into the minikube node
	@$(INFO) "Loading $(REPORT_IMAGE) into minikube (profile=$(CLUSTER_NAME))..."
	@docker save $(REPORT_IMAGE) -o $(REPORT_IMAGE_TAR)
	@minikube image load $(REPORT_IMAGE_TAR) --profile=$(CLUSTER_NAME) --overwrite=true
	@rm -f $(REPORT_IMAGE_TAR)
	@$(INFO) "Loaded $(REPORT_IMAGE) into the cluster"

redis-deploy: ### Apply the Redis cache ConfigMap, Deployment, and Service, and wait for rollout
	$(INFO) "Applying redis manifests..."
	kubectl apply -n $(NAMESPACE) -f $(MANIFESTS_DIR)/redis-configmap.yaml -f $(MANIFESTS_DIR)/redis-deployment.yaml -f $(MANIFESTS_DIR)/redis-service.yaml
	kubectl rollout status -n $(NAMESPACE) deployment/redis --timeout=120s

api-deploy: api-image-load redis-deploy ### [Step 1] Apply the api ConfigMap, Deployment, Service, and Ingress, and wait for rollout
	$(INFO) "Applying api manifests..."
	kubectl apply -n $(NAMESPACE) -f $(MANIFESTS_DIR)/api-configmap.yaml -f $(MANIFESTS_DIR)/api-deployment.yaml -f $(MANIFESTS_DIR)/api-service.yaml -f $(MANIFESTS_DIR)/api-ingress.yaml
	@# image tag never changes (api:latest), so a plain apply won't restart pods after a rebuild - force it
	kubectl rollout restart -n $(NAMESPACE) deployment/api
	kubectl rollout status -n $(NAMESPACE) deployment/api --timeout=120s

cronjob-deploy: report-image-load ### [Step 1] Apply the report PVC/ConfigMap and the weather-report CronJob
	$(INFO) "Applying report manifests..."
	kubectl apply -n $(NAMESPACE) -f $(MANIFESTS_DIR)/report-pvc.yaml -f $(MANIFESTS_DIR)/report-configmap.yaml -f $(MANIFESTS_DIR)/cronjob.yaml
	@# One-time migration: the CronJob used to be named our-first-cluster-dev (same string as
	@# $(NAMESPACE), confusingly) - clean up the old object so it doesn't linger.
	@kubectl delete cronjob our-first-cluster-dev -n $(NAMESPACE) --ignore-not-found
	$(WARN) "CronJobs have no 'rollout restart' - a freshly-loaded report:latest is picked up automatically by the *next* Job via imagePullPolicy: IfNotPresent. Run 'make report-run-now' to see a change immediately."

report-run-now: ### [Step 6b] Fire the weather-report Job immediately without waiting for the schedule
	$(INFO) "Firing $(REPORT_JOB_NAME) from cronjob/$(CRONJOB_NAME)..."
	kubectl delete job $(REPORT_JOB_NAME) -n $(NAMESPACE) --ignore-not-found
	kubectl create job $(REPORT_JOB_NAME) -n $(NAMESPACE) --from=cronjob/$(CRONJOB_NAME)
	@# `kubectl wait --for=condition=X` only honors ONE terminal condition, and
	@# restartPolicy: OnFailure means a failed Job never satisfies "complete" -
	@# waiting on just that would hang for the full timeout on every failure.
	@# Poll both terminal states directly instead. (Also: once backoffLimit is
	@# hit, the controller deletes the pod, so `kubectl logs` only works on the
	@# success path - check .status.succeeded rather than relying on logs.)
	@elapsed=0; \
	while [ $$elapsed -lt 300 ]; do \
		status=$$(kubectl get job $(REPORT_JOB_NAME) -n $(NAMESPACE) -o jsonpath='{.status.succeeded}:{.status.failed}'); \
		case "$$status" in 1:*|*:1) break ;; esac; \
		sleep 3; elapsed=$$((elapsed + 3)); \
	done
	@kubectl logs -n $(NAMESPACE) job/$(REPORT_JOB_NAME) 2>/dev/null || true
	@if [ "$$(kubectl get job $(REPORT_JOB_NAME) -n $(NAMESPACE) -o jsonpath='{.status.succeeded}')" != "1" ]; then \
		$(ERROR) "Job failed or timed out - inspect with: kubectl describe job $(REPORT_JOB_NAME) -n $(NAMESPACE)"; \
		exit 1; \
	fi

report-fetch: ### [Step 6a/6b] Copy every PDF off the report-output PVC onto your Mac (./reports/)
	kubectl delete pod report-reader -n $(NAMESPACE) --ignore-not-found
	kubectl apply -n $(NAMESPACE) -f $(MANIFESTS_DIR)/report-reader-pod.yaml
	kubectl wait --for=condition=ready pod/report-reader -n $(NAMESPACE) --timeout=60s
	mkdir -p $(REPORTS_LOCAL_DIR)
	kubectl exec -n $(NAMESPACE) report-reader -- tar cf - -C /reports . | tar xf - -C $(REPORTS_LOCAL_DIR)
	kubectl delete pod report-reader -n $(NAMESPACE) --ignore-not-found --wait=false
	@ls -lh $(REPORTS_LOCAL_DIR)
	@open $(REPORTS_LOCAL_DIR)
	$(INFO) "PDFs are in ./$(REPORTS_LOCAL_DIR)"

report-demo: report-run-now report-fetch ### [Step 6b] The one-command workshop path: fire a Job, wait, pull PDFs down

report-purge: ### Wipe PDFs from the PVC (for a clean re-demo)
	kubectl delete pod report-reader -n $(NAMESPACE) --ignore-not-found
	kubectl apply -n $(NAMESPACE) -f $(MANIFESTS_DIR)/report-reader-pod.yaml
	kubectl wait --for=condition=ready pod/report-reader -n $(NAMESPACE) --timeout=60s
	kubectl exec -n $(NAMESPACE) report-reader -- sh -c 'rm -f /reports/weather-report-*.pdf'
	kubectl delete pod report-reader -n $(NAMESPACE) --ignore-not-found --wait=false
	$(INFO) "PVC purged"

report-clean: ### Remove the local ./reports/ directory
	rm -rf $(REPORTS_LOCAL_DIR)
	$(INFO) "Removed ./$(REPORTS_LOCAL_DIR)"

## ---------------------------------------------------------------------------
## Hands-on demos — run these live to see how the cluster actually behaves.
## Each is safe to re-run and leaves the cluster in a normal state when done.
## ---------------------------------------------------------------------------

CRONJOB_NAME ?= weather-report

demo-self-heal: ### [Step 2] Delete the running api pod and watch the Deployment recreate it
	$(INFO) "Current api pod:"
	kubectl get pods -n $(NAMESPACE) -l app=api
	$(WARN) "Deleting it now — watch the ReplicaSet controller replace it (Ctrl+C once you see the new pod Running)..."
	kubectl delete pod -n $(NAMESPACE) -l app=api --wait=false
	kubectl get pods -n $(NAMESPACE) -l app=api -w

demo-rolling-update: api-image-load ### [Step 3] Edit applications/api/main.py first, then run this to roll it out with zero downtime
	$(WARN) "Restarting rollout — the old pod stays up until the new one is Ready (maxUnavailable: 0)..."
	kubectl rollout restart -n $(NAMESPACE) deployment/api
	kubectl rollout status -n $(NAMESPACE) deployment/api --timeout=120s
	kubectl get pods -n $(NAMESPACE) -l app=api
	$(WARN) "The old pod just terminated — if api-port-forward was running, it's dropped. Ctrl+C and re-run 'make api-port-forward' before the next demo that needs it."

demo-break-probe: ### [Step 4] Break the api readiness probe on purpose and watch the rollout stall safely
	$(WARN) "Patching readinessProbe to a path that doesn't exist (/readyy)..."
	kubectl patch deployment api -n $(NAMESPACE) --type=json \
		-p='[{"op":"replace","path":"/spec/template/spec/containers/0/readinessProbe/httpGet/path","value":"/readyy"}]'
	-kubectl rollout status -n $(NAMESPACE) deployment/api --timeout=20s
	$(WARN) "Rollout stalled as expected — the old pod is still serving traffic. Go diagnose it:"
	@echo "  kubectl get pods -n $(NAMESPACE) -l app=api"
	@echo "  kubectl describe pod -n $(NAMESPACE) -l app=api"
	@echo "  kubectl logs -n $(NAMESPACE) -l app=api"
	@echo "Then run: make demo-fix-probe"

demo-fix-probe: ### [Step 4] Revert the readiness probe and let the rollout complete
	$(INFO) "Restoring the correct readinessProbe path (/ready)..."
	kubectl patch deployment api -n $(NAMESPACE) --type=json \
		-p='[{"op":"replace","path":"/spec/template/spec/containers/0/readinessProbe/httpGet/path","value":"/ready"}]'
	kubectl rollout status -n $(NAMESPACE) deployment/api --timeout=60s
	$(WARN) "The stalled rollout just completed and the old pod terminated — if api-port-forward was running, it's dropped. Ctrl+C and re-run 'make api-port-forward' before the next demo that needs it."

demo-ingress: ### [Step 5] Port-forward to ingress-nginx and route through the api Ingress rule (keep running in a separate terminal)
	$(INFO) "Forwarding localhost:8888 -> ingress-nginx-controller:80 (Ctrl+C to stop)..."
	$(WARN) "In another terminal: curl -H 'Host: api.our-first-cluster.local' http://localhost:8888/health"
	kubectl port-forward -n ingress-nginx svc/ingress-nginx-controller 8888:80

demo-cronjob: ### [Step 6a] Temporarily fire the CronJob every 2 minutes and watch it run on its own
	$(WARN) "Setting schedule to */2 * * * * (was weekly)..."
	kubectl patch cronjob $(CRONJOB_NAME) -n $(NAMESPACE) --type=merge -p '{"spec":{"schedule":"*/2 * * * *"}}'
	$(WARN) "Watching for the controller to auto-schedule a Job (up to ~2 min, Ctrl+C once you see one)..."
	$(WARN) "Once a Job shows Complete, run: make report-fetch"
	kubectl get jobs -n $(NAMESPACE) -w

demo-cronjob-reset: ### [Step 6a] Restore the CronJob's normal weekly schedule
	kubectl patch cronjob $(CRONJOB_NAME) -n $(NAMESPACE) --type=merge -p '{"spec":{"schedule":"0 9 * * 1"}}'
	$(INFO) "Schedule restored to weekly (Mon 9am)"

demo-configmap: ### [Step 7] Change a ConfigMap value and see it show up only after a restart
	$(INFO) "Current value from inside the running pod:"
	@echo "  curl http://localhost:$(API_LOCAL_PORT)/  ->  environment field"
	$(WARN) "Patching api-config: APP_ENV=minikube -> demo-live-edit..."
	kubectl patch configmap api-config -n $(NAMESPACE) --type=merge -p '{"data":{"APP_ENV":"demo-live-edit"}}'
	$(WARN) "Env vars from a ConfigMap are only read at container start — the running pod hasn't changed yet."
	@echo "  curl http://localhost:$(API_LOCAL_PORT)/   (still shows the old value)"
	@echo "Then run: make demo-configmap-apply to actually pick it up"

demo-configmap-apply: ### [Step 7] Restart the Deployment so it picks up the current ConfigMap values
	$(INFO) "Restarting rollout to pick up the new ConfigMap values..."
	kubectl rollout restart -n $(NAMESPACE) deployment/api
	kubectl rollout status -n $(NAMESPACE) deployment/api --timeout=120s
	@echo "  curl http://localhost:$(API_LOCAL_PORT)/   (now shows the new value)"
	$(WARN) "The old pod just terminated — if api-port-forward was running, it's dropped. Ctrl+C and re-run 'make api-port-forward' before Step 8's cache demos."

demo-configmap-reset: ### [Step 7] Restore the ConfigMap's default values and roll them out
	kubectl apply -n $(NAMESPACE) -f $(MANIFESTS_DIR)/api-configmap.yaml
	kubectl rollout restart -n $(NAMESPACE) deployment/api
	kubectl rollout status -n $(NAMESPACE) deployment/api --timeout=120s
	$(INFO) "ConfigMap and pods restored to defaults"
	$(WARN) "The old pod just terminated — if api-port-forward was running, it's dropped. Ctrl+C and re-run 'make api-port-forward' before Step 8's cache demos."

demo-cache: ### [Step 8] Call the same location twice and watch the second response come from Redis
	$(WARN) "Needs 'make api-port-forward' running in another terminal"
	$(INFO) "First call (expect \"cache\": \"miss\")..."
	curl -sS http://localhost:$(API_LOCAL_PORT)/weather/london
	@echo
	$(INFO) "Second call (expect \"cache\": \"hit\")..."
	curl -sS http://localhost:$(API_LOCAL_PORT)/weather/london
	@echo

demo-cache-outage: ### [Step 8] Kill Redis and prove the api still serves weather data without it
	$(WARN) "Needs 'make api-port-forward' running in another terminal"
	$(WARN) "Scaling redis to 0 replicas to simulate an outage..."
	kubectl scale deployment/redis -n $(NAMESPACE) --replicas=0
	kubectl wait --for=delete pod -l app=redis -n $(NAMESPACE) --timeout=30s 2>/dev/null || true
	$(INFO) "Calling the weather endpoint with Redis down (expect \"cache\": \"unavailable\", still 200 OK)..."
	curl -sS http://localhost:$(API_LOCAL_PORT)/weather/london
	@echo
	@echo "Then run: make demo-cache-outage-reset"

demo-cache-outage-reset: ### [Step 8] Bring Redis back after the outage demo
	kubectl scale deployment/redis -n $(NAMESPACE) --replicas=1
	kubectl rollout status -n $(NAMESPACE) deployment/redis --timeout=60s
	$(INFO) "Redis restored"