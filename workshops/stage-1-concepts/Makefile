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

K8S_TF_DIR := terraform
K8S_VAR_FILES := -var-file=envs/shared.tfvars -var-file=envs/dev/vars.tfvars -var-file=envs/dev/us-east-1/vars.tfvars
K8S_KUBECONFIG := $(K8S_TF_DIR)/kubeconfig

run-floci:
	docker compose up

API_DIR := ../../applications/api
API_IMAGE := api:latest

# FLOCI's k3s node mirrors this exact registry host to its emulated ECR
# (see terraform/provider.tf and the node's /etc/rancher/k3s/registries.yaml),
# so pushing here from the host and pulling it from inside the cluster both
# hit the same registry. Path-style URI (FLOCI_SERVICES_ECR_URI_STYLE=path in
# docker-compose.yaml) is used instead of the *.localhost subdomain form
# because not every docker daemon auto-trusts resolved *.localhost hostnames
# as insecure — bare "localhost" is always trusted, no daemon config needed.
ECR_ACCOUNT := 000000000000
ECR_REGISTRY := localhost:5100
ECR_REPO := api
API_ECR_IMAGE := $(ECR_REGISTRY)/$(ECR_ACCOUNT)/$(AWS_DEFAULT_REGION)/$(ECR_REPO):latest

api-build:
	@$(INFO) "Building $(API_IMAGE) from $(API_DIR)"
	@docker build -t $(API_IMAGE) $(API_DIR)
	@$(INFO) "Built $(API_IMAGE)"

api-push: api-build
	@$(INFO) "Pushing $(API_ECR_IMAGE)"
	@docker tag $(API_IMAGE) $(API_ECR_IMAGE)
	@docker push $(API_ECR_IMAGE)
	@$(INFO) "Pushed $(API_ECR_IMAGE) (visible to the cluster via the containerd registry mirror)"

k8s-apply:
	@$(INFO) "Initializing and applying EKS (k3s-backed) demo infrastructure"
	@cd $(K8S_TF_DIR) && terraform init
	@cd $(K8S_TF_DIR) && terraform apply -auto-approve $(K8S_VAR_FILES)
	@# floci-ecr-registry's container name is global on the host, so if another
	@# FLOCI-based project already created it, this project's k3s node won't be
	@# on the same docker network and image pulls will hit ImagePullBackOff.
	@docker network connect stage-1-concepts_default floci-ecr-registry 2>/dev/null || true
	@CLUSTER_NAME=$$(cd $(K8S_TF_DIR) && terraform output -raw cluster_name); \
	aws eks update-kubeconfig --name $$CLUSTER_NAME --kubeconfig $(K8S_KUBECONFIG) >/dev/null; \
	$(INFO) "Cluster ready. Kubeconfig written to $(K8S_KUBECONFIG) (see: make k8s-status)"

k8s-status:
	@tput civis; trap 'tput cnorm; exit' EXIT INT TERM; \
	clear; \
	while true; do \
		tput cup 0 0; \
		kubectl --kubeconfig $(K8S_KUBECONFIG) get pods -n workspace; \
		kubectl --kubeconfig $(K8S_KUBECONFIG) get svc -n workspace; \
		tput ed; \
		sleep 2; \
	done

k8s-open-api:
	@$(INFO) "Port-forwarding weather-api to http://localhost:8000 (Ctrl+C to stop)"
	@kubectl --kubeconfig $(K8S_KUBECONFIG) port-forward pod/weather-api -n workspace 8000:8000

k8s-open-svc-api:
	@$(INFO) "Port-forwarding weather-api Service to http://localhost:8000 (Ctrl+C to stop)"
	@kubectl --kubeconfig $(K8S_KUBECONFIG) port-forward svc/weather-api -n workspace 8000:8000

k8s-destroy:
	@$(INFO) "Destroying EKS (k3s-backed) demo infrastructure"
	@cd $(K8S_TF_DIR) && terraform destroy -auto-approve $(K8S_VAR_FILES)
	@rm -f $(K8S_KUBECONFIG)

k8s-create-namespace:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) create namespace workspace

run-pod:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) run weather-api --image=$(API_ECR_IMAGE) -n workspace --restart=Never

delete-pod:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) delete pod weather-api -n workspace

describe-pod:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) describe pod weather-api -n workspace

logs-pod:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) logs pod/weather-api -n workspace

create-deployment:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) create deployment weather-api --image=$(API_ECR_IMAGE) -n workspace

expose-deployment:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) expose deployment weather-api --port=8000 --target-port=8000 -n workspace

logs-deployment:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) logs deployment/weather-api -n workspace

delete-deployment:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) delete deployment weather-api -n workspace

delete-service:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) delete service weather-api -n workspace

# Backup for run-pod: pulls nginx from Docker Hub instead of the local ECR
# emulator, so it still works if Floci's ECR/registry mirror is broken.
# Uses the same pod name so delete-pod/describe-pod/logs-pod work on it too.
run-pod-nginx:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) run nginx --image=nginx:latest -n workspace --restart=Never

delete-pod-nginx:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) delete pod nginx -n workspace

describe-pod-nginx:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) describe pod nginx -n workspace

logs-pod-nginx:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) logs pod/nginx -n workspace

create-deployment-nginx:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) create deployment nginx --image=nginx:latest -n workspace

expose-deployment-nginx:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) expose deployment nginx --port=8000 --target-port=80 -n workspace

open-nginx:
	@$(INFO) "Port-forwarding nginx to http://localhost:8000 (Ctrl+C to stop)"
	@kubectl --kubeconfig $(K8S_KUBECONFIG) port-forward pod/nginx-7c5d8bf9f7-5nkks -n workspace 8000:80

logs-deployment-nginx:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) logs deployment/nginx -n workspace

delete-deployment-nginx:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) delete deployment nginx -n workspace

delete-service-nginx:
	@kubectl --kubeconfig $(K8S_KUBECONFIG) delete service nginx -n workspace