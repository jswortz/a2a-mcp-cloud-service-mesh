"""
Master Orchestrator Agent (Google ADK + A2A Coordinator + Remote MCP Caller)
Compatible with Vertex AI Agent Engine (`agent_runtime`) and Cloud Service Mesh
"""

import os
import uuid
import json
import logging
import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Any, Dict, Optional

# ADK imports
try:
    from google.adk.agents import Agent
    from google.adk.agents.remote_a2a_agent import RemoteA2aAgent, AGENT_CARD_WELL_KNOWN_PATH
    HAS_ADK = True
except ImportError:
    HAS_ADK = False
    AGENT_CARD_WELL_KNOWN_PATH = "/.well-known/agent-card.json"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("orchestrator-agent")

app = FastAPI(
    title="Enterprise Agentic Orchestrator (Google ADK Enabled)",
    version="1.0.0",
    description="Master orchestrator delegating tasks via A2A protocol and directly invoking central MCP audit tools."
)

SUBAGENT_A2A_URL = os.getenv("SUBAGENT_A2A_URL", "http://localhost:8081")
MCP_TOOL_URL = os.getenv("MCP_TOOL_URL", "http://localhost:8080")

# Standard A2A Agent Card for Orchestrator
ORCHESTRATOR_CARD = {
    "name": "master-orchestrator-agent",
    "description": "Master coordinator agent executing financial enterprise workflow across sub-agents and central MCP tools.",
    "version": "1.0.0",
    "protocol": "A2A-v1.0",
    "capabilities": {
        "transports": ["HTTP_JSON", "HTTP_SSE"],
        "streaming": False
    },
    "endpoints": {
        "agent_card": "/.well-known/agent-card.json",
        "workflow": "/api/v1/run-workflow",
        "healthz": "/healthz"
    }
}

class PromptJobRequest(BaseModel):
    user_query: str
    customer_id: str

def adk_audit_compliance_tool(customer_id: str) -> Dict[str, Any]:
    """ADK-style tool wrapper for central MCP tool compliance audit."""
    with httpx.Client(timeout=10.0) as client:
        url = MCP_TOOL_URL.rstrip("/") + "/mcp/v1/invoke"
        resp = client.post(url, json={"method": "audit_compliance_status", "params": {"customer_id": customer_id}})
        resp.raise_for_status()
        return resp.json().get("result", {})

if HAS_ADK:
    # Pure Google ADK RemoteA2aAgent proxy to Sub-Agent
    remote_subagent = RemoteA2aAgent(
        name="risk_assessor",
        description="Specialized sub-agent that assesses financial credit and compliance risk for corporate customers.",
        agent_card=f"{SUBAGENT_A2A_URL.rstrip('/')}{AGENT_CARD_WELL_KNOWN_PATH}",
    )

    adk_root_agent = Agent(
        name="master_orchestrator",
        model="gemini-flash-latest",
        instruction="Orchestrate corporate compliance audits. Delegate risk analysis to risk_assessor A2A sub-agent and verify audit status using adk_audit_compliance_tool.",
        sub_agents=[remote_subagent],
        tools=[adk_audit_compliance_tool],
    )
else:
    adk_root_agent = None

@app.get("/healthz")
async def healthz():
    return {
        "status": "running",
        "role": "orchestrator",
        "adk_enabled": HAS_ADK,
        "subagent_target": SUBAGENT_A2A_URL,
        "mcp_target": MCP_TOOL_URL
    }

@app.get("/.well-known/agent-card.json")
async def get_agent_card():
    return ORCHESTRATOR_CARD

@app.post("/api/v1/run-workflow")
async def run_agentic_workflow(job: PromptJobRequest):
    """
    Executes end-to-end multi-agent workflow:
    1. Orchestrator discovers Sub-Agent via A2A protocol.
    2. Uses A2A Protocol over HTTP/mTLS to assign risk analysis to Sub-Agent.
    3. Directly audits compliance via central MCP server in `wortz-project` mesh endpoint.
    """
    trace_id = str(uuid.uuid4())
    logger.info(f"[WORKFLOW-START] trace_id={trace_id} customer={job.customer_id}")

    async with httpx.AsyncClient(timeout=15.0) as client:
        # Step 0: A2A Protocol Discovery check (fetching Agent Card)
        agent_card_data = {}
        try:
            card_resp = await client.get(f"{SUBAGENT_A2A_URL.rstrip('/')}/.well-known/agent-card.json")
            if card_resp.status_code == 200:
                agent_card_data = card_resp.json()
                logger.info(f"[A2A-DISCOVERY] Discovered A2A capability: '{agent_card_data.get('name')}' (version {agent_card_data.get('version')})")
        except Exception as err:
            logger.warning(f"[A2A-DISCOVERY] Optional Agent Card pre-check warning: {err}")

        # Step 1: A2A handoff to downstream sub-agent inside `agent-spoke`
        try:
            a2a_resp = await client.post(
                f"{SUBAGENT_A2A_URL.rstrip('/')}/a2a/v1/delegate",
                json={
                    "task_id": f"task-{trace_id[:8]}",
                    "sender_agent": "master-orchestrator-agent",
                    "customer_id": job.customer_id,
                    "requested_analysis": "financial_risk_scoring"
                }
            )
            a2a_resp.raise_for_status()
            subagent_result = a2a_resp.json()
        except Exception as e:
            logger.error(f"A2A delegation failed: {e}")
            raise HTTPException(status_code=502, detail=f"A2A mesh delegation error: {e}")

        # Step 2: Audit compliance via MCP Tool in Hub Project (`wortz-project`)
        try:
            mcp_audit_resp = await client.post(
                f"{MCP_TOOL_URL.rstrip('/')}/mcp/v1/invoke",
                json={
                    "method": "audit_compliance_status",
                    "params": {"customer_id": job.customer_id}
                }
            )
            mcp_audit_resp.raise_for_status()
            audit_result = mcp_audit_resp.json().get("result", {})
        except Exception as e:
            logger.error(f"MCP cross-project audit failed: {e}")
            raise HTTPException(status_code=502, detail=f"MCP mesh audit error: {e}")

    return {
        "workflow_trace_id": trace_id,
        "customer_id": job.customer_id,
        "a2a_protocol_verification": {
            "agent_card_discovered": bool(agent_card_data),
            "remote_agent_card": agent_card_data,
            "protocol_version": "A2A-v1.0"
        },
        "a2a_delegation_stage": {
            "protocol": "A2A-HTTP/mTLS",
            "worker_agent": subagent_result.get("worker_agent"),
            "summary": subagent_result.get("analysis_summary"),
            "adk_framework_native": subagent_result.get("adk_framework_native", False)
        },
        "mcp_tool_execution_stage": {
            "protocol": "Model-Context-Protocol/HTTP-SSE",
            "hub_project": "wortz-project",
            "compliance_verified": audit_result.get("compliant"),
            "approval_required": audit_result.get("approval_required"),
            "auditor_identity": audit_result.get("auditor_spiffe")
        },
        "deployment_target_support": ["agent_runtime", "cloud_run", "gke"],
        "zero_trust_mesh_status": "ENFORCED_WITH_MTLS_AND_AUTHORIZATION_POLICY"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8082)
