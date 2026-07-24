# How to Use Google Cloud Service Mesh (CSM) with A2A Protocol and Remote MCP Tools

This enterprise reference architecture guide explains how **Google Cloud Service Mesh (CSM)** provides zero-trust identity, multi-project service discovery, and fine-grained authorization policies for **Agent-to-Agent (A2A)** collaboration and remote **Model Context Protocol (MCP)** tool execution.

---

## 📑 Table of Contents
1. [Architectural Overview](#1-architectural-overview)
2. [Why Cloud Service Mesh for A2A & MCP?](#2-why-cloud-service-mesh-for-a2a--mcp)
3. [SPIFFE Workload Identities Across Projects](#3-spiffe-workload-identities-across-projects)
4. [Cross-Project Service Discovery (`*.clusterset.local`)](#4-cross-project-service-discovery-clustersetlocal)
5. [Zero-Trust Authorization Policies (`AuthorizationPolicy`)](#5-zero-trust-authorization-policies-authorizationpolicy)
6. [Architectural Comparison: Cloud Service Mesh vs. Agent Engine](#6-architectural-comparison-cloud-service-mesh-vs-agent-engine)
7. [Deploy & Verification Runbook](#7-deploy--verification-runbook)

---

## 1. Architectural Overview

The environment spans two distinct Google Cloud projects configured as a **GKE Fleet Hub-and-Spoke**:

```
                       HUB PROJECT: `wortz-project`
  ┌──────────────────────────────────────────────────────────────────────────┐
  │  Fleet Host & Multi-Project Service Mesh Control Plane                   │
  │                                                                          │
  │  Namespace: `shared-tools`                                               │
  │  ┌────────────────────────────────────────────────────────────────────┐  │
  │  │ Central Enterprise MCP Tool Server (HTTP/SSE Transport)            │  │
  │  │ Pod ServiceAccount: `mcp-tool-sa`                                  │  │
  │  │ Port: 8080 (endpoints: /mcp/v1/tools, /mcp/v1/invoke)              │  │
  │  └────────────────────────────────────────────────────────────────────┘  │
  └──────────────────────────────────────────────────────────────────────────┘
                                       ▲
                                       │  Cross-Project Fleet mTLS
                                       │  Enforced by Cloud Service Mesh
                                       │  Host: *.shared-tools.svc.clusterset.local
                                       ▼
                      SPOKE PROJECT: `agent-spoke`
  ┌──────────────────────────────────────────────────────────────────────────┐
  │  Fleet Member Cluster                                                    │
  │                                                                          │
  │  Namespace: `ai-agents`                                                  │
  │  ┌────────────────────────────┐    A2A Protocol   ┌────────────────────┐ │
  │  │ Master Orchestrator Agent  │ ────────────────► │ Domain Sub-Agent   │ │
  │  │ SA: `orchestrator-sa`      │  HTTP/mTLS Port   │ SA: `sub-agent-sa` │ │
  │  │ Port: 8082                 │  /a2a/v1/delegate │ Port: 8081         │ │
  │  └────────────────────────────┘                   └────────────────────┘ │
  └──────────────────────────────────────────────────────────────────────────┘
```

- **Hub Project (`wortz-project`)**: Hosts enterprise governance tools, datastores, and central Remote MCP servers accessible by multiple downstream agent spoke projects.
- **Spoke Project (`agent-spoke`)**: Runs business-domain AI agents that dynamically discover and delegate reasoning tasks using the open **A2A Protocol**.

---

## 2. Why Cloud Service Mesh for A2A & MCP?

Standard local LLM agent setups run MCP servers over desktop `stdio` pipes. In enterprise systems, shifted remote MCP tools and distributed multi-agent systems face critical architectural challenges:

1. **Cryptographic Identity without API Keys**: Every agent and tool running in Kubernetes receives an automatically-rotated X.509 SVID certificate managed by Google Cloud Service Mesh.
2. **Sidecar-Level Policy Enforcement**: Access to financial data tools (`lookup_customer_account`) or delegation APIs (`/a2a/v1/delegate`) is rejected at the Envoy sidecar level before request bytes ever touch Python application code.
3. **Multi-Project Fleet Interoperability**: Cloud Service Mesh connects GKE clusters across separate billing and security project boundaries into a single unified mesh DNS namespace (`*.svc.clusterset.local`).
4. **End-to-End Distributed Tracing**: Cloud Trace injects B3/W3C trace context headers (`X-Cloud-Trace-Context`) across every hop in complex agent reasoning loops (`User Prompt ➔ Orchestrator Agent ➔ A2A Sub-Agent ➔ Central MCP Server`).

---

## 3. SPIFFE Workload Identities Across Projects

Cloud Service Mesh integrates directly with **GKE Workload Identity Federation**. Each Kubernetes ServiceAccount maps directly to a global SPIFFE ID:

| Service / Agent | Namespace | GCP Project | Service Account | SPIFFE SAN Identity String |
|---|---|---|---|---|
| **Master Orchestrator Agent** | `ai-agents` | `agent-spoke` | `orchestrator-sa` | `spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/orchestrator-sa` |
| **Domain Risk Sub-Agent** | `ai-agents` | `agent-spoke` | `sub-agent-sa` | `spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/sub-agent-sa` |
| **Central Enterprise MCP Server** | `shared-tools` | `wortz-project` | `mcp-tool-sa` | `spiffe://wortz-project.svc.id.goog/ns/shared-tools/sa/mcp-tool-sa` |

When Envoy proxies establish TLS connections across project boundaries, they exchange and validate these certificates in mutual TLS (`mode: STRICT`).

---

## 4. Cross-Project Service Discovery (`*.clusterset.local`)

To expose the Hub MCP server to dynamic business agents in the Spoke cluster without public load balancers or public IP exposure:

### Step 1: Export Service from Hub Cluster (`k8s/hub/mcp-server-deploy.yaml`)

```yaml
apiVersion: net.gke.io/v1
kind: ServiceExport
metadata:
  name: mcp-enterprise-service
  namespace: shared-tools
```

### Step 2: Query exported cluster endpoint from Spoke pods

Once exported to the fleet, Google Cloud Service Mesh propagates a global Multi-Cluster Service (MCS) record accessible anywhere in the fleet:

```
http://mcp-enterprise-service.shared-tools.svc.clusterset.local:8080
```

In Python agent code ([src/orchestrator_agent/agent.py](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/src/orchestrator_agent/agent.py)):

```python
MCP_TOOL_URL = os.getenv(
    "MCP_TOOL_URL",
    "http://mcp-enterprise-service.shared-tools.svc.clusterset.local:8080"
)
```

#### GCP Console Verification (Services & Ingress Dashboard)
![GKE Services and Ingress Multi-Cluster Services Dashboard](images/console_gke_services_discovery.png)
*Live Google Cloud Console showing `mcp-enterprise-service` external load balancer, `orchestrator-service`, and `sub-agent-service` active across member clusters.*

---

## 5. Zero-Trust Authorization Policies (`AuthorizationPolicy`)

Google Cloud Service Mesh uses Istio `AuthorizationPolicy` resources to establish zero-trust boundaries at two distinct levels in this architecture:

### Level A: Restricting Central MCP Server Access to Authorized Agents Only
File: [k8s/hub/mcp-server-deploy.yaml](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/k8s/hub/mcp-server-deploy.yaml#L71-L91)

Only pods presenting validated SPIFFE identity certificates for `orchestrator-sa` or `sub-agent-sa` from project `agent-spoke` can invoke `/mcp/v1/*`:

```yaml
apiVersion: security.istio.io/v1beta1
kind: AuthorizationPolicy
metadata:
  name: restrict-mcp-access-to-spoke-agents
  namespace: shared-tools
spec:
  selector:
    matchLabels:
      app: mcp-enterprise-server
  action: ALLOW
  rules:
    - from:
        - source:
            principals:
              - "spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/orchestrator-sa"
              - "spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/sub-agent-sa"
      to:
        - operation:
            methods: ["GET", "POST"]
            paths: ["/mcp/v1/*", "/healthz"]
```

> [!SECURITY]
> Any rouge pod, external internet request, or unauthorized service account inside the fleet trying to curl `http://mcp-enterprise-service.shared-tools.svc.clusterset.local:8080/mcp/v1/invoke` is immediately rejected with HTTP `403 RBAC: access denied` at the sidecar level.

---

### Level B: Restricting A2A Task Delegation to Master Orchestrator Only
File: [k8s/spoke/agents-deploy.yaml](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/k8s/spoke/agents-deploy.yaml#L118-L137)

The Domain Risk Sub-Agent exposes an `/a2a/v1/delegate` endpoint for A2A handoffs. To prevent peer microservices or attackers from forging handoffs directly:

```yaml
apiVersion: security.istio.io/v1beta1
kind: AuthorizationPolicy
metadata:
  name: restrict-a2a-delegation-policy
  namespace: ai-agents
spec:
  selector:
    matchLabels:
      app: sub-agent-worker
  action: ALLOW
  rules:
    - from:
        - source:
            principals:
              - "spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/orchestrator-sa"
      to:
        - operation:
            methods: ["POST"]
            paths: ["/a2a/v1/delegate"]
```

---

## 6. Architectural Comparison: Cloud Service Mesh vs. Agent Engine

This repo supports two deployment architectures. Choose based on your infrastructure strategy:

| Dimension | Option 1: Google Cloud Service Mesh (GKE Multi-Cluster) | Option 2: Vertex AI Agent Engine (`agent_runtime`) |
|---|---|---|
| **Underlying Compute** | GKE Autopilot / Standard clusters across projects | Managed serverless Reasoning Engine containers |
| **Identity Mechanism** | SPIFFE X.509 SVID certificates (`spiffe://...`) | Google IAM & Service Account impersonation |
| **Service Discovery** | GKE Fleet ServiceExport (`*.clusterset.local`) | Agent Card URLs or Reasoning Engine IDs |
| **Network Governance** | Istio `AuthorizationPolicy` & `PeerAuthentication` | VPC-SC & Private Service Connect (PSC) interfaces |
| **Best suited for** | Enterprise K8s teams, multi-cloud / hybrid policies | Managed zero-ops agent teams using `agents-cli deploy` |

---

## 7. Deploy & Verification Runbook

### Prerequisites
- `gcloud` authenticated with access to `wortz-project` (Hub) and `agent-spoke` (Spoke).
- `kubectl` and `terraform >= 1.5`.

### Step 1: Provision Multi-Project Fleet Mesh in Terraform

```bash
cd terraform/
terraform init
terraform apply \
  -var="hub_project_id=wortz-project" \
  -var="spoke_project_id=agent-spoke" \
  -var="region=us-central1"
```

### Step 2: Execute Automated Build and Deployment Script

```bash
chmod +x deploy.sh
./deploy.sh --hub-project=wortz-project --spoke-project=agent-spoke --region=us-central1
```

### Step 3: Trigger Verification Workflow over Mesh

Run an end-to-end multi-agent invocation request directly inside the orchestrator proxy pod:

```bash
kubectl exec -it deployment/orchestrator-agent -n ai-agents -- \
  curl -X POST http://localhost:8082/api/v1/run-workflow \
  -H 'Content-Type: application/json' \
  -d '{"user_query":"Audit credit limit and compliance for enterprise customer", "customer_id":"CUST-1001"}'
```

### Expected End-to-End Trace Verification Output:

```json
{
  "workflow_trace_id": "46fc1654-4bd8-4de2-adfe-4f4ce371b631",
  "customer_id": "CUST-1001",
  "a2a_protocol_verification": {
    "agent_card_discovered": true,
    "protocol_version": "A2A-v1.0"
  },
  "a2a_delegation_stage": {
    "protocol": "A2A-HTTP/mTLS",
    "worker_agent": "spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/sub-agent-sa",
    "summary": "Customer 'Acme Global' assessed at LOW risk profile."
  },
  "mcp_tool_execution_stage": {
    "protocol": "Model-Context-Protocol/HTTP-SSE",
    "hub_project": "wortz-project",
    "compliance_verified": true,
    "auditor_identity": "spiffe://wortz-project.svc.id.goog/ns/shared-tools/sa/mcp-tool-sa"
  },
  "zero_trust_mesh_status": "ENFORCED_WITH_MTLS_AND_AUTHORIZATION_POLICY"
}
```

### Live GCP Console Verification

#### Cloud Trace Distributed Telemetry
![Cloud Trace Distributed Spans](images/console_cloud_trace_spans.png)
*Distributed trace timeline captured in Google Cloud Trace showing spans across agent endpoints.*

#### GKE Workloads & Clusters Status
![GKE Fleet Workloads Deployments](images/console_gke_workloads_overview.png)
*Deployed workloads running in GKE console across Hub (`wortz-project`) and Spoke (`agent-spoke`) clusters.*
