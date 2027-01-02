"""MCP server (stdio) that offers the tools in trade_tools.py to any MCP-capable agent."""
import json
import sys

from trade_tools import TOOLS, call_tool

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")


def handle(message):
    """Return the reply for one JSON-RPC message, or None when no reply is due."""
    if not isinstance(message, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
    if "id" not in message:
        return None
    method, params = message.get("method"), message.get("params") or {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0], "capabilities": {"tools": {}},
                  "serverInfo": {"name": "trade-data", "version": "1.0.0"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [{"name": t["name"], "description": t["description"], "inputSchema": t["input_schema"],
                             "annotations": {"readOnlyHint": t["name"] != "company_report"}} for t in TOOLS]}
    elif method == "tools/call":
        try:
            answer = call_tool(params.get("name"), params.get("arguments"))
        except Exception as e:  # keep the server alive, but report the failure
            print(f"{params.get('name')}: {e!r}", file=sys.stderr)
            answer = {"ok": False, "error": f"Unexpected problem: {e!r}"}
        result = {"content": [{"type": "text", "text": json.dumps(answer, ensure_ascii=False)}],
                  "isError": not answer["ok"]}
    else:
        return {"jsonrpc": "2.0", "id": message["id"],
                "error": {"code": -32601, "message": f"Method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": message["id"], "result": result}


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            reply = handle(json.loads(line))
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON"}}
        if reply:
            print(json.dumps(reply, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
