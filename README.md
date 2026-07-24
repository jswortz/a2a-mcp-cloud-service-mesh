# Enterprise A2A & MCP Architecture with Google Cloud Service Mesh

This repository demonstrates how to architect, secure, and deploy an enterprise agentic AI ecosystem using **Google Cloud Service Mesh (CSM)** spanning a **Hub-and-Spoke** multi-project setup.

---

## 🏗️ Architecture Overview

```
                      HUB PROJECT: `wortz-project`
 ┌──────────────────────────────────────────────────────────────────────────┐
 │  Fleet Host & Multi-Project Service Mesh Control Plane                   │
 │                                                                          │
 │  Namespace: `shared-tools`                                               │
 │  ┌────────────────────────────────────────────────────────────────────┐  │
 │  │ Enterprise Database & Analytics MCP Server (HTTP/SSE Transport)    │  │
 │  │ ServiceAccount: mcp-tool-sa@wortz-project.iam.gserviceaccount.com  │  │
 │  └────────────────────────────────────────────────────────────────────┘  │
 └──────────────────────────────────────────────────────────────────────────┘
                                      ▲
                                      │  Cross-Project Fleet mTLS
                                      │  (Enforced by Cloud Service Mesh)
                                      ▼
                     SPOKE PROJECT: `agent-spoke`
 ┌──────────────────────────────────────────────────────────────────────────┐
 │  Fleet Member Cluster                                                    │
 │                                                                          │
 │  Namespace: `ai-agents`                                                  │
 │  ┌────────────────────────────┐    A2A Protocol   ┌────────────────────┐ │
 │  │ Orchestrator Agent         │ ◄───────────────► │ Domain Sub-Agent   │ │
 │  │ (Delegates tasks & tools)  │   (HTTP/mTLS)     │ (Specialized LLM)  │ │
 │  └────────────────────────────┘                   └────────────────────┘ │
 └──────────────────────────────────────────────────────────────────────────┘
```

---

## 🌟 Why Cloud Service Mesh for A2A & MCP?

1. **Distributed MCP Transport**: Shifts Anthropic's Model Context Protocol (MCP) from local `stdio` to cluster-wide HTTP/SSE endpoints with high availability and load balancing.
2. **Zero-Trust A2A Governance**: Uses SPIFFE-based Workload Identities and Istio/Envoy `AuthorizationPolicy` objects so only whitelisted agent identity certificates can invoke specific MCP tool methods.
3. **Cross-Project Fleet Mesh**: Hub project (`wortz-project`) manages shared tools while Spoke projects (`agent-spoke`) run dynamic business agents, sharing service endpoints across project boundaries via Service Directory and Fleet Service Exports.
4. **Agent Telemetry**: Captures full distributed request traces across multi-hop agent execution loops (`User -> Orchestrator -> Sub-Agent -> MCP Server`) using Cloud Trace.

---

## 📁 Repository Structure

```
.
├── README.md
├── deploy.sh                     # Multi-project setup & deployment automated script
├── terraform/
│   ├── main.tf                   # GKE fleets, Mesh enablement, cross-project bindings
│   └── variables.tf
├── k8s/
│   ├── hub/
│   │   ├── mcp-server-deploy.yaml# Central MCP Server + AuthorizationPolicy
│   │   └── fleet-export.yaml     # ServiceExport for cross-project mesh discovery
│   └── spoke/
│       ├── agents-deploy.yaml    # A2A Orchestrator + Sub-Agent deployments
│       └── peer-authentication.yaml # Strict mTLS enforcement
└── src/
    ├── mcp_server/               # Remote FastMCP / SSE Python tool service
    ├── orchestrator_agent/       # A2A client + MCP tool runner
    └── sub_agent/                # A2A worker agent endpoint
```

---

## 🚀 Deployment Guide

### Prerequisites
- `gcloud` CLI installed and authenticated
- Access to project `wortz-project` (Hub) and `agent-spoke` (Spoke)
- `kubectl` and `terraform` >= 1.5

### Quickstart

```bash
# Set execute permissions
chmod +x deploy.sh

# Run full hub-and-spoke deployment
./deploy.sh --hub-project=wortz-project --spoke-project=agent-spoke --region=us-central1
```
