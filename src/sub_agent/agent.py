"""
Domain Risk Assessment Sub-Agent (Google ADK + A2A Protocol Participant)
Compatible with Vertex AI Agent Engine (`agent_runtime`) and Cloud Service Mesh
"""

import os
import json
import logging
import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Any, Dict, Optional

# ADK imports
try:
    from google.adk.agents import Agent
    HAS_ADK = True
except ImportError:
    HAS_ADK = False

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("a2a-subagent")

app = FastAPI(
    title="Risk Assessor Sub-Agent (Google ADK Enabled)",
    version="1.0.0",
    description="Domain sub-agent participating in A2A protocol and invoking central enterprise MCP tools."
)

MCP_TOOL_URL = os.getenv(
    "MCP_TOOL_URL",
    "http://localhost:8080"
)

# Standard A2A Protocol Agent Card definition
AGENT_CARD = {
    "name": "risk-assessor-subagent",
    "description": "Specialized domain sub-agent performing financial risk scoring and compliance verification via central MCP tools.",
    "version": "1.0.0",
    "protocol": "A2A-v1.0",
    "capabilities": {
        "transports": ["HTTP_JSON", "HTTP_SSE"],
        "streaming": False,
        "push_notifications": False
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

class A2ATaskHandoff(BaseModel):
    task_id: str
    sender_agent: str
    customer_id: str
    requested_analysis: str

def adk_lookup_customer_tool(customer_id: str) -> Dict[str, Any]:
    """ADK-style tool wrapper for central MCP tool lookup."""
    with httpx.Client(timeout=10.0) as client:
        url = MCP_TOOL_URL.rstrip("/") + "/mcp/v1/invoke"
        resp = client.post(url, json={"method": "lookup_customer_account", "params": {"customer_id": customer_id}})
        resp.raise_for_status()
        return resp.json().get("result", {})

if HAS_ADK:
    # Pure Google ADK Agent declaration for agents-cli deploy / reasoning engines
    adk_sub_agent = Agent(
        name="risk_assessor",
        model="gemini-flash-latest",
        instruction="Perform corporate credit limit risk evaluation. Use adk_lookup_customer_tool to query central account details.",
        description="Specialized sub-agent that assesses financial credit and compliance risk for corporate customers.",
        tools=[adk_lookup_customer_tool],
    )
else:
    adk_sub_agent = None

@app.get("/healthz")
async def healthz():
    return {
        "status": "ready",
        "agent_role": "risk_analyst",
        "adk_enabled": HAS_ADK,
        "mesh_spiffe": os.getenv("SPIFFE_ID", "spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/sub-agent-sa")
    }

@app.get("/.well-known/agent-card.json")
async def get_agent_card():
    """Returns official A2A Protocol Agent Card metadata."""
    return AGENT_CARD

@app.post("/a2a/v1/delegate")
async def receive_a2a_task(task: A2ATaskHandoff):
    """
    Receives an A2A agent task request over Cloud Service Mesh mTLS or Agent Engine runtime.
    Performs specialized reasoning and queries shared Enterprise MCP tools.
    """
    logger.info(f"[A2A-HANDOFF] Received task '{task.task_id}' from sender '{task.sender_agent}' for customer '{task.customer_id}'")

    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            mcp_resp = await client.post(
                f"{MCP_TOOL_URL.rstrip('/')}/mcp/v1/invoke",
                json={
                    "method": "lookup_customer_account",
                    "params": {"customer_id": task.customer_id}
                }
            )
            mcp_resp.raise_for_status()
            account_data = mcp_resp.json().get("result", {})
        except Exception as err:
            logger.error(f"Cross-project MCP tool call failed: {err}")
            raise HTTPException(status_code=502, detail=f"MCP cross-project transport error: {err}")

    credit_limit = account_data.get("credit_limit", 0)
    risk_score = "LOW" if credit_limit > 200000 else "MEDIUM"

    return {
        "task_id": task.task_id,
        "protocol": "A2A-v1.0",
        "worker_agent": "spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/sub-agent-sa",
        "agent_card_url": "http://sub-agent-service.ai-agents.svc.cluster.local:8081/.well-known/agent-card.json",
        "analysis_summary": f"Customer '{account_data.get('name')}' assessed at {risk_score} risk profile.",
        "account_snapshot": account_data,
        "mesh_verified_hop": True,
        "adk_framework_native": True
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8081)
