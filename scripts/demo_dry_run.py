#!/usr/bin/env python3
"""One-command AgentBrake demo (dry-run, no chain, no funds).

Drives the MCP server over stdio exactly as an MCP-capable agent would:
initialize -> tools/list -> create_task_budget -> pay_invoice (in-budget)
-> pay_invoice (invalid amount, rejected by validation before any tx)
-> get_budget -> close_budget.

Dry-run shows the exact Soroban contract call each tool would submit.
The brake checks themselves (expiry / allowlist / per-tx cap / total cap)
are enforced by the contract and covered by `cargo test`; live testnet
submission needs AGENTBRAKE_CONTRACT_ID + AGENTBRAKE_SECRET (see README).

Run:  python3 scripts/demo_dry_run.py
"""
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Throwaway testnet-shaped addresses for the dry-run demo only.
OWNER = "GDW2S4PMMI5GWIG4YIW64XM6WQVO6YLR7CJQIKNEHKVY2357O42A3GSX"
AGENT = "G" + "A" * 55
VENDOR = "G" + "B" * 55
TOKEN = "C" + "C" * 55


class Mcp:
    def __init__(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ("AGENTBRAKE_CONTRACT_ID", "AGENTBRAKE_SECRET")}
        self.proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "mcp", "agentbrake_mcp.py")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        self.next_id = 0

    def call(self, method, params=None):
        self.next_id += 1
        msg = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            msg["params"] = params
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        return json.loads(self.proc.stdout.readline())

    def tool(self, name, arguments):
        reply = self.call("tools/call", {"name": name, "arguments": arguments})
        result = reply["result"]
        text = result["content"][0]["text"]
        return result.get("isError", False), text

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=5)


def show(step, is_error, text):
    print(f"\n[{step}] {'REJECTED' if is_error else 'OK'}")
    try:
        print(json.dumps(json.loads(text), indent=2))
    except json.JSONDecodeError:
        print(text)


def main():
    mcp = Mcp()
    try:
        init = mcp.call("initialize")
        print("server:", init["result"]["serverInfo"])
        tools = mcp.call("tools/list")["result"]["tools"]
        print("tools:", ", ".join(t["name"] for t in tools))

        show("1. create budget: cap 1000, per-tx 100, vendor allowlisted, 1h expiry",
             *mcp.tool("create_task_budget", {
                 "owner": OWNER, "agent": AGENT, "token": TOKEN,
                 "total_cap": 1000, "per_tx_cap": 100,
                 "allowlist": [VENDOR], "expires_at": int(time.time()) + 3600}))
        show("2. pay invoice 40 (inside every brake)",
             *mcp.tool("pay_invoice", {"budget_id": 0, "to": VENDOR, "amount": 40}))
        show("3. pay invoice -5 (invalid, stopped before any transaction)",
             *mcp.tool("pay_invoice", {"budget_id": 0, "to": VENDOR, "amount": -5}))
        show("4. read budget back",
             *mcp.tool("get_budget", {"budget_id": 0}))
        show("5. owner closes budget, unspent remainder refunds",
             *mcp.tool("close_budget", {"budget_id": 0}))
    finally:
        mcp.close()
    print("\nDry-run only: nothing was sent on-chain. Contract-side brake "
          "rejections (expired / not allowlisted / over either cap) are "
          "proven by `cargo test`.")


if __name__ == "__main__":
    main()
