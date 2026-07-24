"""
Domain Risk Assessment Sub-Agent (A2A Protocol Participant)
Hosted in Spoke Project (`agent-spoke`) under Cloud Service Mesh
"""

import os
import logging
import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Any, Dict

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("a2a-subagent")

app = FastAPI(title="Risk Assessor Sub-Agent", version="1.0.0")

# Internal MCP Tool Endpoint via Cloud Service Mesh multi-project Fleet DNS
MCP_TOOL_URL = os.getenv(
    "MCP_TOOL_URL",
    "http://mcp-enterprise-service.shared-tools.svc.clusterset.local:8080"
)

class A2ATaskHand-off(BaseModel):
    task_id: str
    sender_agent: str
    customer_id: str
    requested_analysis: str

@app.get("/healthz")
async def healthz():
    return {"status": "ready", "agent_role": "risk_analyst", "mesh_spiffe": os.getenv("SPIFFE_ID")}

@app.post("/a2a/v1/delegate")
async def receive_a2a_task(task: A2ATaskHandoff):
    """
    Receives an A2A agent task request from the Orchestrator Agent over Cloud Service Mesh mTLS.
    Performs specialized reasoning and queries shared Enterprise MCP tools across project boundaries.
    """
    logger.info(f"[A2A-HANDOFF] Received task '{task.task_id}' from Orchestrator Agent '{task.sender_agent}' for customer '{task.customer_id}'")

    # Step 1: Call cross-project MCP tool in `wortz-project` over Mesh
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            mcp_resp = await client.post(
                f"{MCP_TOOL_URL}/mcp/v1/invoke",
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

    # Step 2: Perform domain reasoning / risk evaluation
    credit_limit = account_data.get("credit_limit", 0)
    risk_score = "LOW" if credit_limit > 200000 else "MEDIUM"
    
    return {
        "task_id": task.task_id,
        "worker_agent": "spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/sub-agent-sa",
        "analysis_summary": f"Customer '{account_data.get('name')}' assessed at {risk_score} risk profile.",
        "account_snapshot": account_data,
        "mesh_verified_hop": True
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8081)
