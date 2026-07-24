# Technical Guide: Enterprise Remote MCP Tool Servers over HTTP/SSE

This reference design document explains how to transition Anthropic's **Model Context Protocol (MCP)** from desktop-bound `stdio` subprocesses to cloud-native **Remote MCP Servers** hosted over HTTP/SSE within **Google Cloud Service Mesh (CSM)**.

---

## 📑 Table of Contents
1. [From Desktop stdio to Cloud Remote MCP](#1-from-desktop-stdio-to-cloud-remote-mcp)
2. [HTTP/SSE Transport Architecture](#2-httpsse-transport-architecture)
3. [MCP Method Schemas & Implementation](#3-mcp-method-schemas--implementation)
4. [Validating SPIFFE Workload Identities](#4-validating-spiffe-workload-identities)
5. [Connecting ADK Agents to Remote MCP Servers](#5-connecting-adk-agents-to-remote-mcp-servers)
6. [Security & Observability Checklist](#6-security--observability-checklist)

---

## 1. From Desktop stdio to Cloud Remote MCP

Standard Model Context Protocol implementations spawn local CLI programs on developer machines using standard input/output streams:

```
[Local LLM Client] ──(stdio pipe)──► [Local SQLite MCP Process]
```

In enterprise cloud architecture, thousands of concurrent AI agents running across microservices need access to centralized databases, compliance systems, and legacy APIs. Shifting MCP to cluster-wide HTTP services unlocks:

- **Centralized Credential Scoping**: Individual agents never handle raw DB passwords or API keys.
- **Horizontal Load Balancing**: Scalable HTTP/SSE endpoints backed by Kubernetes Deployments.
- **Network Access Control**: Istio `AuthorizationPolicy` limits which agent workload certificates can call specific tool methods.

---

## 2. HTTP/SSE Transport Architecture

```
                                    GOOGLE CLOUD SERVICE MESH
  ┌───────────────────────┐             (Envoy Sidecar)             ┌─────────────────────────┐
  │ ADK Agent             │  POST /mcp/v1/invoke (TLS mTLS)          │ Enterprise MCP Server    │
  │ (Orchestrator Pod)    │ ───────────────────────────────────────►│ FastAPI / Uvicorn       │
  │                       │  X-Forwarded-Client-Cert Header         │ Port: 8080              │
  └───────────────────────┘                                         └─────────────────────────┘
```

The server exposes three foundational HTTP endpoints:
1. `GET /.well-known/mcp-service.json`: Metadata discovery (`tools_endpoint`, `invoke_endpoint`).
2. `GET /mcp/v1/tools`: Enumerates exposed MCP tools with JSON schemas.
3. `POST /mcp/v1/invoke`: Executes a specific tool method payload.

---

## 3. MCP Method Schemas & Implementation

Here is the exact production implementation from [src/mcp_server/main.py](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/src/mcp_server/main.py):

### Tool Discovery (`GET /mcp/v1/tools`)

```python
@app.get("/mcp/v1/tools")
async def list_tools():
    return {
        "tools": [
            {
                "name": "lookup_customer_account",
                "description": "Retrieve financial account records and governance tier for an enterprise customer ID.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "customer_id": {"type": "string", "description": "Unique Customer identifier e.g. CUST-1001"}
                    },
                    "required": ["customer_id"]
                }
            },
            {
                "name": "audit_compliance_status",
                "description": "Perform real-time compliance check on an account before high-value A2A transactions.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "customer_id": {"type": "string"}
                    },
                    "required": ["customer_id"]
                }
            }
        ]
    }
```

### Tool Invocation (`POST /mcp/v1/invoke`)

```python
@app.post("/mcp/v1/invoke")
async def invoke_tool(req: ToolCallRequest, request: Request):
    # Retrieve client identity certificate string injected by Envoy mTLS sidecar
    spiffe_id = request.headers.get("x-forwarded-client-cert", "unknown-mesh-caller")
    logger.info(f"[MCP-TOOL-INVOKE] Method='{req.method}' CallerIdentity='{spiffe_id}'")

    if req.method == "lookup_customer_account":
        cid = req.params.get("customer_id")
        record = ENTERPRISE_CUSTOMERS.get(cid)
        if not record:
            raise HTTPException(status_code=404, detail=f"Customer ID {cid} not found.")
        return {"result": record, "verified_by_mesh": True}
    
    elif req.method == "audit_compliance_status":
        cid = req.params.get("customer_id")
        record = ENTERPRISE_CUSTOMERS.get(cid, {})
        compliant = record.get("status") == "Active"
        return {
            "result": {
                "customer_id": cid,
                "compliant": compliant,
                "auditor_spiffe": "spiffe://wortz-project.svc.id.goog/ns/shared-tools/sa/mcp-tool-sa"
            }
        }
```

---

## 4. Validating SPIFFE Workload Identities

When Strict mTLS is enabled in Cloud Service Mesh ([k8s/hub/mcp-server-deploy.yaml](file:///usr/local/google/home/jwortz/a2a-mcp-cloud-service-mesh/k8s/hub/mcp-server-deploy.yaml)):

```yaml
apiVersion: security.istio.io/v1beta1
kind: PeerAuthentication
metadata:
  name: default-strict-mtls
  namespace: shared-tools
spec:
  mtls:
    mode: STRICT
```

Envoy intercepts all incoming HTTP connections on port `8080`, completes cryptographic mutual handshakes with the caller proxy, extracts the Subject Alternative Name (SAN), and forwards request headers to Python containing:

```
x-forwarded-client-cert: Hash=...;Subject="";URI=spiffe://agent-spoke.svc.id.goog/ns/ai-agents/sa/orchestrator-sa
```

---

## 5. Connecting ADK Agents to Remote MCP Servers

In Google ADK, connect to remote MCP servers using `SseConnectionParams` or `McpToolset`:

```python
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import SseConnectionParams
from google.adk.agents import Agent

# Remote MCP Server via HTTP/SSE
mcp_tools = McpToolset(
    connection_params=SseConnectionParams(
        url="http://mcp-enterprise-service.shared-tools.svc.clusterset.local:8080/sse"
    ),
    tool_filter=["lookup_customer_account", "audit_compliance_status"]
)

agent = Agent(
    name="auditor",
    model="gemini-flash-latest",
    tools=[mcp_tools]
)
```

---

## 6. Security & Observability Checklist

- [x] **No public load balancers**: Expose MCP servers only within `.clusterset.local` multi-cluster service discovery.
- [x] **Strict mTLS enabled**: Enforce cryptographic Workload Identity verification.
- [x] **Istio `AuthorizationPolicy` active**: Limit callers to specific agent ServiceAccount principals.
- [x] **Cloud Trace integration**: Propagate open-telemetry headers for audit logs.
