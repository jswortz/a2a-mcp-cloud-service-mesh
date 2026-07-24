# How to Enable Agent-to-Agent (A2A) Agents with Google Vertex AI Agent Engine (Agent Runtime)

This guide provides a comprehensive overview of how to build, deploy, and verify multi-agent ecosystems using the **Agent-to-Agent (A2A)** protocol on **Google Vertex AI Agent Engine (Agent Runtime)**.

---

## 📑 Table of Contents
1. [Overview & Architectural Concepts](#1-overview--architectural-concepts)
2. [A2A Protocol Primitives in Google ADK](#2-a2a-protocol-primitives-in-google-adk)
3. [Agent Card Specification](#3-agent-card-specification)
4. [Deployment to Vertex AI Agent Engine](#4-deployment-to-vertex-ai-agent-engine)
5. [IAM & Network Security](#5-iam--network-security)
6. [Publishing to Gemini Enterprise & Agent Registry](#6-publishing-to-gemini-enterprise--agent-registry)
7. [Verification & Debugging](#7-verification--debugging)

---

## 1. Overview & Architectural Concepts

**Vertex AI Agent Engine** (also known as *Agent Runtime* or *Reasoning Engine*) is Google Cloud's serverless managed runtime for Python-based intelligent agents built with the **Agent Development Kit (ADK)** (`google-adk`).

When multiple specialized agents must collaborate across boundaries (e.g., an **Orchestrator Agent** delegating financial analysis to a **Risk Assessor Sub-Agent**), they use the open **Agent-to-Agent (A2A)** protocol.

```
                      AGENT ENGINE RUNTIME (GCP)
  ┌─────────────────────────────────────────────────────────────────┐
  │                                                                 │
  │  ┌─────────────────────────┐        A2A        ┌──────────────┐ │
  │  │ Orchestrator Agent      │ ────────────────► │ Sub-Agent    │ │
  │  │ (Agent Runtime)         │ HTTP/JSON or SSE  │ (A2A Worker) │ │
  │  └─────────────────────────┘                   └──────────────┘ │
  └─────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼ (Remote MCP Invocation)
  ┌─────────────────────────────────────────────────────────────────┐
  │ Central Enterprise MCP Tool Server (HTTP/SSE Transport)         │
  └─────────────────────────────────────────────────────────────────┘
```

### Key Differences between Registration Types

| Feature | ADK Registration (`--registration-type adk`) | A2A Registration (`--registration-type a2a`) |
|---|---|---|
| **Target Runtime** | Default for **Agent Runtime** (`reasoningEngines`) | Default for **Cloud Run** or **GKE**; supported on Agent Runtime |
| **Invocation Contract** | Native `:streamQuery` API (`AdkApp.streaming_agent_run_with_events`) | Standard Agent Card discovery (`/.well-known/agent-card.json`) + `/a2a/...` endpoints |
| **Discovery** | Auto-registered via Vertex AI Reasoning Engine Resource ID | Discovered via public or VPC Agent Card URL |
| **Authentication** | Google IAM Vertex AI API identity | Bearer ID token with service-to-service invocation rights |

---

## 2. A2A Protocol Primitives in Google ADK

Install ADK with A2A support:

```bash
pip install "google-adk[a2a]>=0.1.0"
```

### Exposing an Agent via A2A (`to_a2a`)

In your worker agent service (`sub_agent`), expose the root `Agent` instance over A2A:

```python
from google.adk.agents import Agent
from google.adk.a2a.utils.agent_to_a2a import to_a2a

def assess_credit_risk(customer_id: str) -> dict:
    """Evaluate financial tier risk for customer_id."""
    return {"customer_id": customer_id, "risk_level": "LOW", "approved": True}

risk_agent = Agent(
    name="risk_assessor",
    model="gemini-flash-latest",
    instruction="Evaluate financial account compliance and credit limits.",
    description="Corporate account financial risk assessor sub-agent.",
    tools=[assess_credit_risk],
)

# Launch A2A service on port 8081
if __name__ == "__main__":
    to_a2a(risk_agent, port=8081)
```

### Consuming a Remote A2A Agent (`RemoteA2aAgent`)

In your parent or coordinator agent (`orchestrator_agent`), import the remote worker using `RemoteA2aAgent`:

```python
import os
from google.adk.agents import Agent
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent, AGENT_CARD_WELL_KNOWN_PATH

SUBAGENT_A2A_URL = os.getenv("SUBAGENT_A2A_URL", "http://localhost:8081")

# Create remote delegation proxy
sub_agent_proxy = RemoteA2aAgent(
    name="risk_assessor",
    description="Specialized sub-agent that assesses financial credit and compliance risk.",
    agent_card=f"{SUBAGENT_A2A_URL}{AGENT_CARD_WELL_KNOWN_PATH}",
)

orchestrator_agent = Agent(
    name="master_orchestrator",
    model="gemini-flash-latest",
    instruction="Coordinate client requests. Delegate risk scoring to risk_assessor.",
    sub_agents=[sub_agent_proxy],
)
```

---

## 3. Agent Card Specification

Every A2A agent automatically serves an **Agent Card** at:

```
GET /.well-known/agent-card.json
```

Sample specification returned by `to_a2a`:

```json
{
  "name": "risk_assessor",
  "description": "Corporate account financial risk assessor sub-agent.",
  "version": "1.0.0",
  "capabilities": {
    "a2a_version": "1.0",
    "supported_transports": ["HTTP_JSON", "HTTP_SSE"]
  },
  "endpoints": {
    "invoke": "/a2a/v1/invoke",
    "delegate": "/a2a/v1/delegate"
  }
}
```

---

## 4. Deployment to Vertex AI Agent Engine

### Scaffolding Configuration

Ensure your `pyproject.toml` or `deployment_metadata.json` identifies the deployment target:

```json
{
  "project_id": "YOUR_PROJECT_ID",
  "region": "us-central1",
  "deployment_target": "agent_runtime",
  "remote_agent_runtime_id": "projects/123456789/locations/us-central1/reasoningEngines/987654321"
}
```

### Deploying using `agents-cli`

```bash
# Non-blocking async deployment
agents-cli deploy \
  --project="YOUR_PROJECT_ID" \
  --region="us-central1" \
  --memory="4Gi" \
  --cpu="1" \
  --min-instances=1 \
  --max-instances=10 \
  --no-wait

# Check deployment completion
agents-cli deploy --status
```

---

## 5. IAM & Network Security

When A2A agents call across project or service boundaries on Google Cloud:

1. **Service Account Identity**:
   Assign a dedicated service account to each deployed agent (e.g., `orchestrator-sa@PROJECT.iam.gserviceaccount.com`).
2. **Cloud Run / Agent Runtime Invoker Role**:
   Grant `roles/run.servicesInvoker` or `roles/aiplatform.user` to the Orchestrator service account on the downstream worker endpoint:
   ```bash
   gcloud run services add-iam-policy-binding sub-agent-worker \
     --region=us-central1 \
     --member="serviceAccount:orchestrator-sa@PROJECT.iam.gserviceaccount.com" \
     --role="roles/run.servicesInvoker"
   ```
3. **Private Service Connect (PSC)**:
   For zero-public-internet VPC topologies, pass `--network-attachment` during `agents-cli deploy`:
   ```bash
   agents-cli deploy --network-attachment="projects/HOST_PROJECT/regions/us-central1/networkAttachments/agent-vpc-attachment"
   ```

---

## 6. Publishing to Gemini Enterprise & Agent Registry

Once deployed, register the agent with **Gemini Enterprise** or view it in **Agent Registry**:

### Gemini Enterprise Registration

```bash
# For Agent Runtime (ADK native mode)
agents-cli publish gemini-enterprise \
  --registration-type adk \
  --agent-runtime-id "projects/PROJECT/locations/us-central1/reasoningEngines/ENGINE_ID" \
  --gemini-enterprise-app-id "projects/PROJECT/locations/global/collections/default_collection/engines/APP_ID"

# For Cloud Run / GKE A2A Endpoint
agents-cli publish gemini-enterprise \
  --registration-type a2a \
  --agent-card-url "https://sub-agent-worker-xyz.us-east1.run.app/.well-known/agent-card.json" \
  --gemini-enterprise-app-id "projects/PROJECT/locations/global/collections/default_collection/engines/APP_ID"
```

### Fleet-wide Agent Inspection in Agent Registry

```bash
# List all registered agents across your project
gcloud alpha agent-registry agents list --project=YOUR_PROJECT_ID --location=us-central1

# Describe an agent
gcloud alpha agent-registry agents describe risk-assessor --location=us-central1
```

---

## 7. Verification & Debugging

### Testing an A2A Agent with `agents-cli`

```bash
agents-cli run \
  --url "https://us-central1-aiplatform.googleapis.com/v1/projects/PROJECT/locations/us-central1/reasoningEngines/ENGINE_ID" \
  --mode a2a \
  "Assess credit risk for customer CUST-1001"
```

### Inspecting Reasoning Engine Logs

When troubleshooting cross-agent calls:

```bash
gcloud logging read \
  "resource.type=aiplatform.googleapis.com/ReasoningEngine AND textPayload:streaming_agent_run_with_events" \
  --project=YOUR_PROJECT_ID \
  --limit=20 \
  --format="table(timestamp,severity,textPayload)"
```
