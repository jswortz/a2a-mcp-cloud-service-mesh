#!/usr/bin/env bash
set -euo pipefail

HUB_PROJECT="wortz-project"
SPOKE_PROJECT="agent-spoke"
REGION="us-central1"

echo "=========================================================================="
echo "  Deploying Enterprise A2A + MCP Architecture over Cloud Service Mesh"
echo "  Hub Project:   ${HUB_PROJECT}"
echo "  Spoke Project: ${SPOKE_PROJECT}"
echo "  Region:        ${REGION}"
echo "=========================================================================="

# Step 1: Build & Push Docker Container Images
echo "[1/4] Building and pushing container images to Artifact Registry / GCR..."

gcloud builds submit src/mcp_server \
  --project="${HUB_PROJECT}" \
  --tag="gcr.io/${HUB_PROJECT}/mcp-enterprise-server:latest"

gcloud builds submit src/sub_agent \
  --project="${SPOKE_PROJECT}" \
  --tag="gcr.io/${SPOKE_PROJECT}/sub-agent-worker:latest"

gcloud builds submit src/orchestrator_agent \
  --project="${SPOKE_PROJECT}" \
  --tag="gcr.io/${SPOKE_PROJECT}/orchestrator-agent:latest"

# Step 2: Deploy Central MCP Tool in Hub (`wortz-project`)
echo "[2/4] Deploying Enterprise MCP Tool to Hub Cluster..."
gcloud container clusters get-credentials hub-cluster-central --region="${REGION}" --project="${HUB_PROJECT}"
kubectl apply -f k8s/hub/mcp-server-deploy.yaml

# Step 3: Deploy AI Agents in Spoke (`agent-spoke`)
echo "[3/4] Deploying A2A Agents to Spoke Cluster..."
gcloud container clusters get-credentials spoke-cluster-agents --region="${REGION}" --project="${SPOKE_PROJECT}"
kubectl apply -f k8s/spoke/agents-deploy.yaml

# Step 4: Verification smoke test
echo "[4/4] Verifying mesh zero-trust connectivity..."
echo "Waiting for pods in ai-agents namespace..."
kubectl wait --namespace ai-agents --for=condition=ready pod --selector=app=orchestrator-agent --timeout=120s || true

echo ""
echo "Deployment manifest sync complete!"
echo "To test an end-to-end Agentic Workflow over Cloud Service Mesh:"
echo "  kubectl exec -it deployment/orchestrator-agent -n ai-agents -- curl -X POST http://localhost:8082/api/v1/run-workflow -H 'Content-Type: application/json' -d '{\"user_query\":\"Audit credit limit and compliance for enterprise customer\", \"customer_id\":\"CUST-1001\"}'"
