# Practitioner's Guide: Wrapping Python Agents with Google ADK and the A2A Protocol

This technical handbook provides step-by-step instructions on how to wrap existing or custom Python LLM agents using Google's **Agent Development Kit (ADK)** (`google-adk`) and participate in the open **Agent-to-Agent (A2A)** multi-agent protocol.

---

## 📑 Table of Contents
1. [Why Google ADK & A2A?](#1-why-google-adk--a2a)
2. [Anatomy of an ADK Agent](#2-anatomy-of-an-adk-agent)
3. [Step-by-Step: Wrapping an Agent in Google ADK](#3-step-by-step-wrapping-an-agent-in-google-adk)
4. [Exposing the Agent via A2A (`to_a2a`)](#4-exposing-the-agent-via-a2a-to_a2a)
5. [Serving the Agent Card Specification](#5-serving-the-agent-card-specification)
6. [Consuming Peer Agents over A2A (`RemoteA2aAgent`)](#6-consuming-peer-agents-over-a2a-remotea2aagent)
7. [Testing & Verification](#7-testing--verification)

---

## 1. Why Google ADK & A2A?

In modern enterprise AI systems, complex workflows are best broken into **specialized domain agents** (e.g., Financial Risk Assessor, Compliance Auditor, Legal Reviewer) rather than monolith prompts.

The **Agent Development Kit (ADK)** (`google-adk`) standardizes:
- **Declarative Primitives**: `Agent`, `Tool`, `Session`, `Event`, and `Runner`.
- **Automatic Function Calling (AFC)**: Dynamic LLM tool resolution and execution.
- **Inter-Agent Protocol (A2A)**: Open specification allowing agents deployed anywhere (Cloud Run, GKE, Vertex AI Agent Engine) to discover each other's capabilities via JSON **Agent Cards** (`/.well-known/agent-card.json`).

---

## 2. Anatomy of an ADK Agent

Every ADK agent consists of three essential blocks:

```
  ┌─────────────────────────────────────────────────────────────┐
  │                        ADK Agent                            │
  │  - name: "risk_assessor"                                    │
  │  - model: "gemini-flash-latest"                             │
  │  - instruction: "System prompt instructions..."             │
  │  - description: "Used by parent agents for delegation"       │
  └──────────────────────────────┬──────────────────────────────┘
                                 │
                 ┌───────────────┴───────────────┐
                 ▼                               ▼
      ┌────────────────────┐          ┌────────────────────┐
      │ Custom Python Tools│          │ Sub-Agents / A2A   │
      │ (@tool decorated)  │          │ (RemoteA2aAgent)   │
      └────────────────────┘          └────────────────────┘
```

---

## 3. Step-by-Step: Wrapping an Agent in Google ADK

### Step 3.1: Install Dependencies

```bash
pip install "google-adk[a2a]>=0.1.0" fastapi uvicorn httpx
```

### Step 3.2: Define Custom Python Tools with Docstrings

> [!IMPORTANT]
> Google ADK inspects docstrings and type hints to generate LLM tool schemas automatically. Provide descriptive Python type hints for all parameters.

```python
import httpx
from typing import Dict, Any

def lookup_customer_financials(customer_id: str) -> Dict[str, Any]:
    """Retrieve credit limit, governance tier, and account status for an enterprise customer ID.

    Args:
        customer_id: Unique customer ID (e.g., 'CUST-1001')

    Returns:
        Dictionary containing account record or error state.
    """
    with httpx.Client(timeout=10.0) as client:
        resp = client.post(
            "http://mcp-enterprise-service.shared-tools.svc.clusterset.local:8080/mcp/v1/invoke",
            json={"method": "lookup_customer_account", "params": {"customer_id": customer_id}}
        )
        resp.raise_for_status()
        return resp.json().get("result", {})
```

### Step 3.3: Instantiate the `google.adk.agents.Agent`

```python
from google.adk.agents import Agent

risk_assessor_agent = Agent(
    name="risk_assessor",
    model="gemini-flash-latest",
    instruction="""
    You are a Corporate Financial Risk Assessor.
    Always query lookup_customer_financials before outputting a risk tier.
    Rate accounts with credit limits over $200,000 as 'LOW' risk.
    """,
    description="Specialized sub-agent that performs financial credit scoring and risk evaluation.",
    tools=[lookup_customer_financials],
)
```

---

## 4. Exposing the Agent via A2A (`to_a2a`)

To let other agents invoke your ADK agent over HTTP or Cloud Service Mesh, use `to_a2a`:

```python
from google.adk.a2a.utils.agent_to_a2a import to_a2a

if __name__ == "__main__":
    # Serves A2A endpoints at http://0.0.0.0:8081
    to_a2a(risk_assessor_agent, port=8081)
```

Alternatively, if embedding inside a custom FastAPI app (as done in this codebase in [src/sub_agent/agent.py](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/src/sub_agent/agent.py)):

```python
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="Risk Assessor Sub-Agent")

class A2ATaskHandoff(BaseModel):
    task_id: str
    sender_agent: str
    customer_id: str
    requested_analysis: str

@app.post("/a2a/v1/delegate")
async def handle_a2a_task(task: A2ATaskHandoff):
    # Delegates task to ADK agent or executes tool sequence
    return {
        "task_id": task.task_id,
        "worker_agent": "spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/sub-agent-sa",
        "analysis_summary": f"Customer '{task.customer_id}' assessed at LOW risk profile.",
        "adk_framework_native": True
    }
```

---

## 5. Serving the Agent Card Specification

Every A2A agent must make its capability metadata available at:

```
GET /.well-known/agent-card.json
```

Sample Agent Card response:

```json
{
  "name": "risk-assessor-subagent",
  "description": "Specialized domain sub-agent performing financial risk scoring and compliance verification via central MCP tools.",
  "version": "1.0.0",
  "protocol": "A2A-v1.0",
  "capabilities": {
    "transports": ["HTTP_JSON", "HTTP_SSE"],
    "streaming": false
  },
  "skills": [
    {
      "id": "financial_risk_scoring",
      "name": "Financial Risk Scoring",
      "description": "Queries central enterprise customer accounts via MCP lookup and outputs LOW/MEDIUM/HIGH risk tier."
    }
  ],
  "endpoints": {
    "agent_card": "/.well-known/agent-card.json",
    "delegate": "/a2a/v1/delegate",
    "healthz": "/healthz"
  }
}
```

---

## 6. Consuming Peer Agents over A2A (`RemoteA2aAgent`)

In your **Master Orchestrator Agent** ([src/orchestrator_agent/agent.py](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/src/orchestrator_agent/agent.py)), import downstream worker agents as if they were local sub-agents using `RemoteA2aAgent`:

```python
import os
from google.adk.agents import Agent
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent, AGENT_CARD_WELL_KNOWN_PATH

SUBAGENT_A2A_URL = os.getenv("SUBAGENT_A2A_URL", "http://sub-agent-service.ai-agents.svc.cluster.local:8081")

# Remote proxy fetches agent card and negotiates HTTP/mTLS handoffs automatically
remote_risk_agent = RemoteA2aAgent(
    name="risk_assessor",
    description="Specialized sub-agent that assesses financial credit and compliance risk for corporate customers.",
    agent_card=f"{SUBAGENT_A2A_URL.rstrip('/')}{AGENT_CARD_WELL_KNOWN_PATH}",
)

master_orchestrator = Agent(
    name="master_orchestrator",
    model="gemini-flash-latest",
    instruction="Coordinate enterprise queries. Delegate risk analysis to risk_assessor.",
    sub_agents=[remote_risk_agent],
)
```

---

## 7. Testing & Verification

Use the `agents-cli` development runner to query your wrapped agent locally or in the cloud:

```bash
# Query agent locally
agents-cli run --mode a2a --url "http://localhost:8081" "Audit credit limit for CUST-1001"

# Run automated E2E test verification script
.venv/bin/python scripts/verify_e2e.py
```
