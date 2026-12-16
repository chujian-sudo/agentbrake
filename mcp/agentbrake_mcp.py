#!/usr/bin/env python3
"""AgentBrake MCP server (stdio, JSON-RPC 2.0, stdlib only).

Exposes the Soroban task-budget vault to any MCP-capable agent:
  create_task_budget / pay_invoice / get_budget / close_budget

Safety model: the contract is the brake, this server is only a steering
wheel. It never holds funds and cannot widen a budget; every payment is
re-checked on-chain (expiry, allowlist, per-tx cap, total cap).

Modes:
  - Dry-run (default when AGENTBRAKE_CONTRACT_ID or AGENTBRAKE_SECRET is
    unset): validates arguments locally and returns the exact contract
    call it *would* make, with "dry_run": true. Nothing is sent.
  - Live testnet: both env vars set and `stellar-sdk` installed. Signs
    with AGENTBRAKE_SECRET (testnet throwaway only) and submits to the
    Soroban testnet RPC. The secret is read from the environment and is
    never printed or logged.

Run:  python3 mcp/agentbrake_mcp.py
"""
import json
import os
import sys
import time

RPC_URL = os.environ.get("AGENTBRAKE_RPC_URL", "https://soroban-testnet.stellar.org")
CONTRACT_ID = os.environ.get("AGENTBRAKE_CONTRACT_ID", "")
SECRET = os.environ.get("AGENTBRAKE_SECRET", "")

TOOLS = [
    {
        "name": "create_task_budget",
        "description": "Fence off funds for one agent task: escrows total_cap and sets the per-transaction cap, recipient allowlist and expiry the contract will enforce.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "owner": {"type": "string", "description": "Owner Stellar address (G...)"},
                "agent": {"type": "string", "description": "Agent Stellar address allowed to pay (G...)"},
                "token": {"type": "string", "description": "Token contract address (C...)"},
                "total_cap": {"type": "integer", "minimum": 1},
                "per_tx_cap": {"type": "integer", "minimum": 1},
                "allowlist": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "expires_at": {"type": "integer", "description": "Unix timestamp"},
            },
            "required": ["owner", "agent", "token", "total_cap", "per_tx_cap", "allowlist", "expires_at"],
        },
    },
    {
        "name": "pay_invoice",
        "description": "Pay from a task budget. Reverts on-chain (nothing moves) if expired, recipient not allowlisted, or either cap would be exceeded. Returns cumulative spent; the receipt is emitted as an on-chain event.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "budget_id": {"type": "integer", "minimum": 0},
                "to": {"type": "string"},
                "amount": {"type": "integer", "minimum": 1},
            },
            "required": ["budget_id", "to", "amount"],
        },
    },
    {
        "name": "get_budget",
        "description": "Read a budget: caps, spent so far, allowlist, expiry, closed flag. Remaining = total_cap - spent.",
        "inputSchema": {
            "type": "object",
            "properties": {"budget_id": {"type": "integer", "minimum": 0}},
            "required": ["budget_id"],
        },
    },
    {
        "name": "close_budget",
        "description": "Owner-only: seal a budget and refund the unspent remainder to the owner.",
        "inputSchema": {
            "type": "object",
            "properties": {"budget_id": {"type": "integer", "minimum": 0}},
            "required": ["budget_id"],
        },
    },
]


def _is_address(value, prefixes):
    return isinstance(value, str) and len(value) == 56 and value[0] in prefixes


def validate(name, args):
    """Mirror the contract's own checks so bad calls fail before any tx."""
    if name == "create_task_budget":
        for field in ("owner", "agent"):
            if not _is_address(args.get(field), "G"):
                return f"{field} must be a 56-char G... address"
        if not _is_address(args.get("token"), "C"):
            return "token must be a 56-char C... contract address"
        if not isinstance(args.get("total_cap"), int) or args["total_cap"] <= 0:
            return "total_cap must be a positive integer"
        if not isinstance(args.get("per_tx_cap"), int) or not 0 < args["per_tx_cap"] <= args["total_cap"]:
            return "per_tx_cap must be positive and <= total_cap"
        allow = args.get("allowlist")
        if not allow or not all(_is_address(a, "GC") for a in allow):
            return "allowlist must be a non-empty list of Stellar addresses"
        if not isinstance(args.get("expires_at"), int) or args["expires_at"] <= int(time.time()):
            return "expires_at must be a future unix timestamp"
    elif name == "pay_invoice":
        if not isinstance(args.get("budget_id"), int) or args["budget_id"] < 0:
            return "budget_id must be a non-negative integer"
        if not _is_address(args.get("to"), "GC"):
            return "to must be a Stellar address"
        if not isinstance(args.get("amount"), int) or args["amount"] <= 0:
            return "amount must be a positive integer"
    elif name in ("get_budget", "close_budget"):
        if not isinstance(args.get("budget_id"), int) or args["budget_id"] < 0:
            return "budget_id must be a non-negative integer"
    else:
        return f"unknown tool {name}"
    return None


def contract_call(name, args):
    """(function_name, ordered argument values) for the Soroban contract."""
    if name == "create_task_budget":
        return "create_budget", [args[k] for k in
                ("owner", "agent", "token", "total_cap", "per_tx_cap", "allowlist", "expires_at")]
    if name == "pay_invoice":
        return "pay", [args["budget_id"], args["to"], args["amount"]]
    if name == "get_budget":
        return "get_budget", [args["budget_id"]]
    return "close_budget", [args["budget_id"]]


def invoke_live(function, values):
    from stellar_sdk import Keypair, Network, SorobanServer, TransactionBuilder, scval, xdr
    from stellar_sdk.soroban_rpc import GetTransactionStatus

    # Types are positional per the contract ABI; encode explicitly.
    encoders = {
        "create_budget": [scval.to_address, scval.to_address, scval.to_address,
                          scval.to_int128, scval.to_int128,
                          lambda a: scval.to_vec([scval.to_address(x) for x in a]),
                          scval.to_uint64],
        "pay": [scval.to_uint64, scval.to_address, scval.to_int128],
        "get_budget": [scval.to_uint64],
        "close_budget": [scval.to_uint64],
    }
    params = [enc(v) for enc, v in zip(encoders[function], values)]
    kp = Keypair.from_secret(SECRET)
    server = SorobanServer(RPC_URL)
    account = server.load_account(kp.public_key)
    tx = (TransactionBuilder(source_account=account,
                             network_passphrase=Network.TESTNET_NETWORK_PASSPHRASE,
                             base_fee=100)
          .append_invoke_contract_function_op(CONTRACT_ID, function, params)
          .set_timeout(300).build())
    prepared = server.prepare_transaction(tx)
    prepared.sign(kp)
    sent = server.send_transaction(prepared)
    if sent.status.value == "ERROR":
        raise RuntimeError(f"send failed: {sent.error_result_xdr}")
    for _ in range(60):
        got = server.get_transaction(sent.hash)
        if got.status == GetTransactionStatus.SUCCESS:
            meta = xdr.TransactionMeta.from_xdr(got.result_meta_xdr)
            soroban = meta.v3.soroban_meta if meta.v3 else meta.v4.soroban_meta
            return {"tx_hash": sent.hash, "return_value": str(scval.to_native(soroban.return_value))}
        if got.status == GetTransactionStatus.FAILED:
            raise RuntimeError(f"tx {sent.hash} failed on-chain (a brake check may have rejected it)")
        time.sleep(2)
    raise RuntimeError(f"tx {sent.hash} not confirmed in time")


def call_tool(name, args):
    problem = validate(name, args or {})
    if problem:
        return {"isError": True, "content": [{"type": "text", "text": problem}]}
    function, values = contract_call(name, args)
    if not CONTRACT_ID or not SECRET:
        result = {"dry_run": True, "contract": CONTRACT_ID or "<unset>",
                  "function": function, "args": values,
                  "note": "Set AGENTBRAKE_CONTRACT_ID and AGENTBRAKE_SECRET (testnet) to submit for real."}
    else:
        try:
            result = {"dry_run": False, "function": function, **invoke_live(function, values)}
        except Exception as exc:  # surfaced to the agent, never swallowed
            return {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
    return {"content": [{"type": "text", "text": json.dumps(result)}]}


def handle(msg):
    method, mid = msg.get("method"), msg.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
            "serverInfo": {"name": "agentbrake", "version": "0.1.0"}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params", {})
        return {"jsonrpc": "2.0", "id": mid,
                "result": call_tool(params.get("name"), params.get("arguments"))}
    if mid is None:  # notification, e.g. notifications/initialized
        return None
    return {"jsonrpc": "2.0", "id": mid,
            "error": {"code": -32601, "message": f"method not found: {method}"}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            reply = handle(json.loads(line))
        except Exception as exc:
            reply = {"jsonrpc": "2.0", "id": None,
                     "error": {"code": -32700, "message": str(exc)}}
        if reply is not None:
            print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()
