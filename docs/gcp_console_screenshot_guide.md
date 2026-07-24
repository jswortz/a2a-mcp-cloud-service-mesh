# Google Cloud Console Verification & Screenshot Runbook

Use this reference guide to navigate to the exact Google Cloud Console dashboards to view your deployed **Cloud Service Mesh**, **GKE Fleet**, **Multi-Cluster Services**, **Cloud Trace**, and **Agent Engine** resources.

---

## 🌐 Quick-Link Dashboard Matrix

> Replace `YOUR_HUB_PROJECT` (e.g., `wortz-project-352116`) and `YOUR_SPOKE_PROJECT` (e.g., `agent-spoke`) in the URLs below.

| Architectural Component | What to Verify / Capture in Screenshot | Google Cloud Console Direct Link |
|---|---|---|
| **1. Cloud Service Mesh Topology & mTLS Map** | Visual multi-project network mesh graph showing traffic between `ai-agents` namespace (Spoke) and `shared-tools` namespace (Hub) with green padlock icons indicating Strict mTLS encryption. | [Open Service Mesh Dashboard](https://console.cloud.google.com/kubernetes/mesh) |
| **2. GKE Fleet Multi-Cluster Management** | Fleet membership connecting `hub-cluster-central` (`wortz-project`) and `spoke-cluster-agents` (`agent-spoke`) under a unified multi-project Fleet Host. | [Open GKE Fleet Clusters](https://console.cloud.google.com/kubernetes/list) |
| **3. Multi-Cluster Service Discovery (`*.clusterset.local`)** | Exported service `mcp-enterprise-service` showing `ServiceExport` status active across Fleet members. | [Open Multi-Cluster Services](https://console.cloud.google.com/kubernetes/discovery) |
| **4. Cloud Trace (Distributed Multi-Hop Agent Loops)** | End-to-end telemetry timeline spanning `User Query ➔ Master Orchestrator ➔ Sub-Agent (A2A) ➔ Central MCP Tool Server`. | [Open Cloud Trace Telemetry](https://console.cloud.google.com/traces/list) |
| **5. Cloud Logging (Envoy SPIFFE Identity Headers)** | Logs showing Envoy proxy validating caller certificates (`x-forwarded-client-cert: URI=spiffe://...`) on `/mcp/v1/invoke`. | [Open Cloud Logging Query](https://console.cloud.google.com/logs/query) |
| **6. Container Registry / Artifact Registry Images** | Built Docker images (`mcp-enterprise-server:latest`, `sub-agent-worker:latest`, `orchestrator-agent:latest`). | [Open Artifact Registry](https://console.cloud.google.com/artifacts) |
| **7. Vertex AI Agent Registry (Serverless Option)** | Fleet-wide record of registered ADK / A2A agents and reasoning engines. | [Open Agent Registry](https://console.cloud.google.com/vertex-ai/agents/registry) |

---

## 📸 Captured Live Console Screenshots & Verification Evidence

### 1. GKE Fleet Clusters & Workloads Status

#### GKE Cluster Health (`spoke-cluster-agents`)
![GKE Clusters Overview - Spoke Cluster 100% Healthy](images/console_gke_clusters_overview.png)

*Verification:* Multi-project Fleet member `spoke-cluster-agents` (`us-west1-a`) shows `100% healthy` and `100% up to date`.

#### Fleet-Wide Workloads (`hub-cluster-central` & `spoke-cluster-agents`)
![GKE Workloads Overview - 2/2 Pod Replicas Active](images/console_gke_workloads_overview.png)

*Verification:*
- **`mcp-enterprise-server`**: `2/2` pods OK in namespace `shared-tools` on cluster `hub-cluster-central` (`wortz-project`).
- **`orchestrator-agent`**: `2/2` pods OK in namespace `ai-agents` on cluster `spoke-cluster-agents-membership` (`agent-spoke`).
- **`sub-agent-worker`**: `2/2` pods OK in namespace `ai-agents` on cluster `spoke-cluster-agents-membership` (`agent-spoke`).

---

### 2. Multi-Cluster Services & Endpoint Discovery (`*.clusterset.local`)

#### Gateways, Services & Ingress View
![Gateways Services and Ingress Discovery Dashboard](images/console_gke_services_discovery.png)

![Gateways Services and Ingress Active Endpoints](images/console_gke_services_ingress.png)

*Verification:*
- **`mcp-enterprise-service`** (`External load balancer`): Port `8080` active (`104.196.227.164:8080`) serving `shared-tools` on cluster `hub-cluster-central`.
- **`orchestrator-service`** (`Cluster IP`): `34.118.225.177` active in namespace `ai-agents` on cluster `spoke-cluster-agents-membership`.
- **`sub-agent-service`** (`Cluster IP`): `34.118.229.111` active in namespace `ai-agents` on cluster `spoke-cluster-agents-membership`.

---

### 3. Cloud Trace OpenTelemetry Service Spans

#### Cloud Trace Explorer Distributed Latency Waterfall
![Cloud Trace Explorer - OpenTelemetry Distributed Agent Spans](images/console_cloud_trace_spans.png)

*Verification:* End-to-end OpenTelemetry service spans recorded for `/`, `/a2a/app`, and `/api` showing multi-agent tracing over recent executions.

---

## 📸 Step-by-Step Screenshot Collection Checklist

### Screenshot 1: Cloud Service Mesh Traffic Graph & Strict mTLS Status
1. Navigate to **Google Cloud Console ➔ Anthos / Service Mesh ➔ Services** (`https://console.cloud.google.com/kubernetes/mesh`).
2. Select namespace `shared-tools` (Hub) and `ai-agents` (Spoke).
3. Click **Topology View**.
4. **Screenshot Target**: Capture the visual nodes showing `orchestrator-agent ➔ sub-agent-worker ➔ mcp-enterprise-server` with active mTLS indicators (`mTLS Mode: STRICT`).

---

### Screenshot 2: Multi-Cluster Service Export (`mcp-enterprise-service.shared-tools.svc.clusterset.local`)
1. Navigate to **Kubernetes Engine ➔ Services & Ingress ➔ Multi-Cluster Services** (`https://console.cloud.google.com/kubernetes/discovery`).
2. Look for `mcp-enterprise-service` under namespace `shared-tools`.
3. **Screenshot Target**: Capture the table showing cluster exported status across `hub-cluster-central` and matching imported cluster slice on `spoke-cluster-agents`. (See visual evidence: `images/console_gke_services_discovery.png`).

---

### Screenshot 3: Cloud Trace Multi-Agent Distributed Trace
1. Navigate to **Trace ➔ Trace List** (`https://console.cloud.google.com/traces/list`).
2. Filter by HTTP path `/api/v1/run-workflow` or text `workflow_trace_id`.
3. Click into a latency trace waterfall.
4. **Screenshot Target**: Capture the multi-hop spans (See visual evidence: `images/console_cloud_trace_spans.png`):
   - Span 1: `POST /api/v1/run-workflow` (Orchestrator Agent)
   - Span 2: `POST /a2a/v1/delegate` (A2A Handoff to Sub-Agent over mTLS)
   - Span 3: `POST /mcp/v1/invoke` (Sub-Agent calling `lookup_customer_account` on Central MCP)
   - Span 4: `POST /mcp/v1/invoke` (Orchestrator calling `audit_compliance_status` on Central MCP)

---

### Screenshot 4: SPIFFE Workload Identity Authorization Policy Audit Logs
1. Navigate to **Logging ➔ Logs Explorer** (`https://console.cloud.google.com/logs/query`).
2. Run this filter:
   ```log
   resource.type="k8s_container"
   textPayload=~"(MCP-TOOL-INVOKE|A2A-HANDOFF|x-forwarded-client-cert)"
   ```
3. **Screenshot Target**: Expand a log row showing caller identity verification:
   ```json
   {
     "message": "[MCP-TOOL-INVOKE] Method='lookup_customer_account' CallerIdentity='URI=spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/sub-agent-sa'"
   }
   ```

---

### Screenshot 5: Vertex AI Agent Registry (Serverless A2A Runtime)
1. Navigate to **Vertex AI ➔ Agent Registry** (`https://console.cloud.google.com/vertex-ai/agents/registry`).
2. **Screenshot Target**: View `risk-assessor-subagent` and `master-orchestrator-agent` with active A2A agent card metadata and endpoints.
