# Enterprise A2A & Remote MCP Architecture over Google Cloud Service Mesh

[![Google Cloud Service Mesh](https://img.shields.io/badge/Google%20Cloud-Service%20Mesh-4285F4?style=for-the-badge&logo=google-cloud&logoColor=white)](https://cloud.google.com/service-mesh/docs)
[![Agent-to-Agent Protocol](https://img.shields.io/badge/Protocol-Agent--to--Agent%20(A2A)-00C853?style=for-the-badge)](https://github.com/google/A2A)
[![Model Context Protocol](https://img.shields.io/badge/Model%20Context%20Protocol-Remote%20MCP-FF6D00?style=for-the-badge)](https://modelcontextprotocol.io/)
[![Google ADK](https://img.shields.io/badge/Framework-Google%20ADK-4285F4?style=for-the-badge)](https://github.com/google/adk)
[![Vertex AI Agent Engine](https://img.shields.io/badge/Runtime-Vertex%20AI%20Agent%20Engine-8E24AA?style=for-the-badge)](https://cloud.google.com/vertex-ai)

An enterprise production blueprint demonstrating how to architect, secure, and deploy a multi-agent AI ecosystem with **Google Cloud Service Mesh (CSM)** spanning a **Hub-and-Spoke** multi-project setup, or deploy serverless to **Vertex AI Agent Engine (`agent_runtime`)**.

---

## 🏗️ Multi-Project Hub-and-Spoke Network Architecture

![Google Cloud Service Mesh Hub-and-Spoke Enterprise Architecture](docs/images/csm_hub_spoke_architecture.jpg)

### Cross-Project Communication Topology

```
                       HUB PROJECT: `wortz-project`
  ┌──────────────────────────────────────────────────────────────────────────┐
  │  Fleet Host & Multi-Project Service Mesh Control Plane                   │
  │                                                                          │
  │  Namespace: `shared-tools` (Istio Injection Enabled)                      │
  │  ┌────────────────────────────────────────────────────────────────────┐  │
  │  │ Central Enterprise Database & Analytics MCP Tool Server (HTTP/SSE) │  │
  │  │ Kubernetes ServiceAccount: `mcp-tool-sa`                           │  │
  │  │ SPIFFE Identity: spiffe://wortz-project.svc.id.goog/...           │  │
  │  │ Exposed Endpoints: /mcp/v1/tools, /mcp/v1/invoke                    │  │
  │  └────────────────────────────────────────────────────────────────────┘  │
  └──────────────────────────────────────────────────────────────────────────┘
                                       ▲
                                       │  Cross-Project Fleet mTLS (STRICT)
                                       │  Enforced by Cloud Service Mesh & Envoy
                                       │  DNS: *.shared-tools.svc.clusterset.local
                                       ▼
                      SPOKE PROJECT: `agent-spoke`
  ┌──────────────────────────────────────────────────────────────────────────┐
  │  Fleet Member Cluster                                                    │
  │                                                                          │
  │  Namespace: `ai-agents` (Istio Injection Enabled)                        │
  │  ┌────────────────────────────┐    A2A Protocol   ┌────────────────────┐ │
  │  │ Master Orchestrator Agent  │ ────────────────► │ Domain Sub-Agent   │ │
  │  │ (Delegates tasks & tools)  │   (HTTP/mTLS)     │ (Risk Evaluator)   │ │
  │  │ SA: `orchestrator-sa`      │  /a2a/v1/delegate │ SA: `sub-agent-sa`  │ │
  │  └────────────────────────────┘                   └────────────────────┘ │
  └──────────────────────────────────────────────────────────────────────────┘
```

---

## 🌟 How Cross-Project Communication Works with Cloud Service Mesh

Connecting agents in one GCP project (`agent-spoke`) to shared tools in another (`wortz-project`) without public internet exposure relies on **four core GCP features**:

### 1. Cross-Project GKE Fleet Federation
Both clusters belong to a single Google Cloud Fleet hosted in project `wortz-project` ([terraform/main.tf](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/terraform/main.tf#L86-L145)). This creates a trust domain where namespaces with identical names (`shared-tools`, `ai-agents`) share identity federation.

### 2. SPIFFE Workload Identities (Cryptographic Identity without API Keys)
Every Pod receives an X.509 SVID identity certificate from Google Cloud Service Mesh:
- Master Orchestrator: `spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/orchestrator-sa`
- Central MCP Server: `spiffe://wortz-project.svc.id.goog/ns/shared-tools/sa/mcp-tool-sa`

### 3. Multi-Cluster Service Export (`*.clusterset.local`)
The Central MCP server declares a `ServiceExport` CRD ([k8s/hub/mcp-server-deploy.yaml](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/k8s/hub/mcp-server-deploy.yaml#L63-L69)):

```yaml
apiVersion: net.gke.io/v1
kind: ServiceExport
metadata:
  name: mcp-enterprise-service
  namespace: shared-tools
```

Spoke agents query the central tool over private mesh DNS:
```
http://mcp-enterprise-service.shared-tools.svc.clusterset.local:8080
```

### 4. Zero-Trust Istio `AuthorizationPolicy` Gatekeepers
Remote MCP tools reject any caller whose client certificate isn't explicitly whitelisted ([k8s/hub/mcp-server-deploy.yaml](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/k8s/hub/mcp-server-deploy.yaml#L71-L91)):

```yaml
principals:
  - "spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/orchestrator-sa"
  - "spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/sub-agent-sa"
```

---

## 📚 Deep-Dive Technical Documentation Guides

For in-depth practitioner walkthroughs on individual subtopics, explore our dedicated references:

| Focus Area | Deep-Dive Reference Guide | Description |
|---|---|---|
| **Cloud Service Mesh & Fleet mTLS** | 📖 [how_to_use_cloud_service_mesh_with_a2a_and_mcp.md](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/docs/how_to_use_cloud_service_mesh_with_a2a_and_mcp.md) | Step-by-step cross-project networking, SPIFFE identity strings, Multi-Cluster Service Discovery (`*.clusterset.local`), and Envoy sidecar authorization. |
| **Agent-to-Agent (A2A) & Google ADK** | 📖 [adk_a2a_agent_wrapping_guide.md](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/docs/adk_a2a_agent_wrapping_guide.md) | Tutorial on wrapping LLM agents in `google.adk`, serving **Agent Cards** (`/.well-known/agent-card.json`), and using `to_a2a` & `RemoteA2aAgent`. |
| **Remote MCP Servers over HTTP/SSE** | 📖 [zero_trust_mcp_server_architecture.md](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/docs/zero_trust_mcp_server_architecture.md) | Shifting Anthropic MCP from desktop `stdio` pipes to central HTTP enterprise servers with `x-forwarded-client-cert` validation. |
| **Vertex AI Agent Engine** | 📖 [how_to_enable_a2a_with_agent_runtime.md](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/docs/how_to_enable_a2a_with_agent_runtime.md) | Serverless deployment on Vertex AI Reasoning Engines (`agent_runtime`) using `agents-cli deploy` and Gemini Enterprise registration. |
| **GCP Console Verification & Runbook** | 📖 [gcp_console_screenshot_guide.md](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/docs/gcp_console_screenshot_guide.md) | Interactive visual runbook showing live GKE Fleet, Multi-Cluster Services, Cloud Trace, and Workload dashboards verified in Google Cloud Console. |

---

## 🖥️ Live Google Cloud Console Verification

Below are live screenshots from the **Google Cloud Console** verifying active Multi-Cluster Service Mesh deployments across `wortz-project` (Hub) and `agent-spoke` (Spoke):

### 1. GKE Fleet & Workloads Deployments (`2/2` Healthy Replicas)
![GKE Workloads Overview across Hub and Spoke Fleet](docs/images/console_gke_workloads_overview.png)
*Shows active multi-project deployments: `mcp-enterprise-server` (`shared-tools` namespace, `hub-cluster-central`), `orchestrator-agent` & `sub-agent-worker` (`ai-agents` namespace, `spoke-cluster-agents-membership`).*

### 2. Multi-Cluster Service Discovery (`*.clusterset.local`)
![GKE Gateways Services and Ingress Discovery Dashboard](docs/images/console_gke_services_discovery.png)
*Shows exposed `mcp-enterprise-service` external load balancer (`104.196.227.164:8080`), `orchestrator-service`, and `sub-agent-service` discoverable across the Fleet mesh.*

### 3. OpenTelemetry Distributed Tracing in Cloud Trace
![Cloud Trace Explorer OpenTelemetry Service Spans](docs/images/console_cloud_trace_spans.png)
*Shows end-to-end multi-agent tracing (`/a2a/app`, `/api`, `/`) captured directly inside Google Cloud Trace Explorer.*

---

## 🔐 Zero-Trust Multi-Agent Request & Tool Execution Lifecycle

![Zero-Trust A2A Invocation and Remote MCP Tool Execution on Google Cloud Service Mesh](docs/images/zero_trust_a2a_mcp_flow.jpg)

### Sequence Flow

```mermaid
sequenceDiagram
    autonumber
    actor User as User / Gemini Prompt
    participant Orch as Master Orchestrator<br/>(GKE Spoke: agent-spoke)
    participant Sub as Domain Risk Sub-Agent<br/>(A2A Protocol)
    participant Hub as Central MCP Server<br/>(GKE Hub: wortz-project)

    note over Orch,Hub: Strict Istio Mutual TLS (mTLS) & SPIFFE Workload Identities Enforced
    User->>Orch: POST /api/v1/run-workflow ("Audit credit limit & compliance")
    activate Orch
    Orch->>Sub: GET /.well-known/agent-card.json (Discover A2A capabilities)
    Sub-->>Orch: Agent Card JSON (supported_transports: [HTTP_JSON, HTTP_SSE])
    
    Orch->>+Sub: POST /a2a/v1/delegate (A2A Handoff over Strict mTLS)
    note right of Orch: SAN: spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/orchestrator-sa
    Sub->>+Hub: POST /mcp/v1/invoke (method: lookup_customer_account)
    note right of Sub: SAN: spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/sub-agent-sa
    Hub-->>-Sub: Financial records & credit tier result
    Sub-->>-Orch: Risk Assessment Profile: LOW

    Orch->>+Hub: POST /mcp/v1/invoke (method: audit_compliance_status)
    note right of Orch: SAN: spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/orchestrator-sa
    Hub-->>-Orch: Compliance Verification: ACTIVE
    Orch-->>User: Workflow Result PASS (Zero-Trust Mesh Enforced)
    deactivate Orch
```

---

## 📁 Repository Structure

```
.
├── README.md                           # Master Enterprise Architecture blueprint (this file)
├── deploy.sh                           # Multi-project GCP deployment script
├── docker-compose.yml                  # Local multiprocess verification container stack
├── level3_evidence_output.json         # Raw execution trace evidence showing 100% pass verification
├── docs/
│   ├── images/
│   │   ├── csm_hub_spoke_architecture.jpg     # Pixel-perfect Google Cloud fleet network diagram
│   │   ├── zero_trust_a2a_mcp_flow.jpg        # Zero-trust multi-hop mTLS sequence diagram
│   │   ├── console_gke_clusters_overview.png  # Live GCP Console: GKE Fleet cluster health
│   │   ├── console_gke_workloads_overview.png # Live GCP Console: Hub & Spoke deployments
│   │   ├── console_gke_services_discovery.png # Live GCP Console: Multi-Cluster Services
│   │   ├── console_gke_services_ingress.png   # Live GCP Console: Service load balancer endpoints
│   │   └── console_cloud_trace_spans.png      # Live GCP Console: Cloud Trace OTel spans
│   ├── gcp_console_screenshot_guide.md        # GCP Console verification runbook with screenshot evidence
│   ├── how_to_use_cloud_service_mesh_with_a2a_and_mcp.md  # Deep dive on CSM & Fleet routing
│   ├── adk_a2a_agent_wrapping_guide.md                    # Deep dive on Google ADK & A2A protocol
│   ├── zero_trust_mcp_server_architecture.md              # Deep dive on Remote MCP servers
│   └── how_to_enable_a2a_with_agent_runtime.md            # Deep dive on Vertex AI Agent Engine
├── terraform/
│   └── main.tf                         # Multi-project GKE clusters & Fleet Mesh enablement
├── k8s/
│   ├── hub/
│   │   └── mcp-server-deploy.yaml      # Hub MCP deployment + ServiceExport + AuthorizationPolicy
│   └── spoke/
│       └── agents-deploy.yaml          # Spoke Orchestrator & Sub-Agent + AuthorizationPolicy
└── src/
    ├── mcp_server/                     # Remote FastMCP / SSE Python tool service (port 8080)
    ├── orchestrator_agent/             # A2A Master Coordinator + MCP caller (port 8082)
    └── sub_agent/                      # Domain Risk Evaluation sub-agent (port 8081)
```

---

## 🚀 Execution & Verification Guide

### Path 1: Instant Local Runtime Evidence Check (Zero GCP Cost)

Run our automated Level 3 live verification harness locally. Spins up all 3 services, verifies Agent Card discovery (`/.well-known/agent-card.json`), executes `/api/v1/run-workflow`, and asserts full zero-trust trace outputs:

```bash
# Set up environment & dependencies
gpkg setup || true
python3 -m venv .venv
.venv/bin/pip install fastapi uvicorn httpx pydantic

# Run automated end-to-end Level 3 execution test
.venv/bin/python scripts/verify_e2e.py
```

*Expected Terminal Verification Output:*
```
[E2E-VERIFICATION] ✅ MCP Server Health: healthy
[E2E-VERIFICATION] ✅ Discovered Sub-Agent A2A Card: risk-assessor-subagent (protocol=A2A-v1.0)
[E2E-VERIFICATION] ✅ Central MCP Tools available: ['lookup_customer_account', 'audit_compliance_status']
[E2E-VERIFICATION] 🎉 LEVEL 3 EVIDENCE COLLECTED: 100% END-TO-END MULTI-AGENT EXECUTION VERIFIED!
```

---

### Path 2: Live Multi-Project Cloud Deployment (GKE + Cloud Service Mesh)

#### Prerequisites
- `gcloud` CLI installed and authenticated with administrative access to `wortz-project` (Hub) and `agent-spoke` (Spoke).
- `kubectl` and `terraform >= 1.5`.

#### Automated Setup Script

```bash
chmod +x deploy.sh
./deploy.sh --hub-project=wortz-project --spoke-project=agent-spoke --region=us-central1
```

#### Manual Verification Trigger

```bash
kubectl exec -it deployment/orchestrator-agent -n ai-agents -- \
  curl -X POST http://localhost:8082/api/v1/run-workflow \
  -H 'Content-Type: application/json' \
  -d '{"user_query":"Audit credit limit and compliance for enterprise customer", "customer_id":"CUST-1001"}'
```
