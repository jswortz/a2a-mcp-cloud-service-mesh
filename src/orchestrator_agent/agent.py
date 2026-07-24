"""
Master Orchestrator Agent (A2A Coordinator + MCP Caller)
Hosted in Spoke Project (`agent-spoke`) under Cloud Service Mesh
"""

import os
import uuid
import logging
import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Any, Dict, Optional

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("orchestrator-agent")

app = FastAPI(title="Enterprise Agentic Orchestrator", version="1.0.0")

SUBAGENT_A2A_URL = os.getenv("SUBAGENT_A2A_URL", "http://sub-agent-service.ai-agents.svc.cluster.local:8081")
MCP_TOOL_URL = os.getenv("MCP_TOOL_URL", "http://mcp-enterprise-service.shared-tools.svc.clusterset.local:8080")

class PromptJobRequest(BaseModel):
    user_query: str
    customer_id: str

@app.get("/healthz")
async def healthz():
    return {"status": "running", "role": "orchestrator"}

@app.post("/api/v1/run-workflow")
async def run_agentic_workflow(job: PromptJobRequest):
    """
    Executes end-to-end multi-agent workflow:
    1. Orchestrator receives objective.
    2. Uses A2A Protocol over Cloud Service Mesh to assign risk analysis to Sub-Agent.
    3. Directly audits compliance via central MCP server in `wortz-project` mesh endpoint.
    """
    trace_id = str(uuid.uuid4())
    logger.info(f"[WORKFLOW-START] trace_id={trace_id} customer={job.customer_id}")

    async with httpx.AsyncClient(timeout=15.0) as client:
        # Step 1: A2A handoff to downstream sub-agent inside `agent-spoke`
        try:
            a2a_resp = await client.post(
                f"{SUBAGENT_A2A_URL}/a2a/v1/delegate",
                json={
                    "task_id": f"task-{trace_id[:8]}",
                    "sender_agent": "orchestrator-agent",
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
                f"{MCP_TOOL_URL}/mcp/v1/invoke",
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
        "a2a_delegation_stage": {
            "protocol": "A2A-HTTP/mTLS",
            "worker_agent": subagent_result.get("worker_agent"),
            "summary": subagent_result.get("analysis_summary")
        },
        "mcp_tool_execution_stage": {
            "protocol": "Model-Context-Protocol/HTTP-SSE",
            "hub_project": "wortz-project",
            "compliance_verified": audit_result.get("compliant"),
            "auditor_identity": audit_result.get("auditor_spiffe")
        },
        "zero_trust_mesh_status": "ENFORCED_WITH_MTLS_AND_AUTHORIZATION_POLICY"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8082)
