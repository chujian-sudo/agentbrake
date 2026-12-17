#!/usr/bin/env python3
"""One-command AgentBrake demo, live on Stellar testnet.

Drives the MCP server over stdio exactly as an MCP-capable agent would,
against the deployed contract (see DEPLOYMENT.md):
  create_task_budget (escrow 10 testnet XLM, per-tx cap 1 XLM,
  one allowlisted vendor, 1h expiry)
  -> pay_invoice 0.4 XLM (inside every brake, receipt event on-chain)
  -> pay_invoice 2 XLM (over the per-tx cap, rejected, nothing moves)
  -> get_budget -> close_budget (9.6 XLM refunded to the owner)

Testnet only, throwaway funds. The signing key is read from the stellar
CLI identity file and passed to the MCP subprocess via its environment;
it is never printed. The vendor is a fresh keypair funded by friendbot
so the payment lands in a real, separate account.

Needs stellar-sdk:  .venv/bin/python scripts/demo_live.py
Prints one JSON object with every tx hash.
"""
import json
import os
import subprocess
import sys
import time
import tomllib
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTRACT_ID = "CBNCGK7HJFIYBNYNW42FN3JSV74VV3ZZXCCHFKADS46AOUPYJTYULKLT"
IDENTITY = os.path.expanduser("~/.config/stellar/identity/agentbrake-throwaway.toml")
STROOP = 10_000_000  # 1 XLM


def load_secret() -> str:
    from stellar_sdk import Keypair

    with open(IDENTITY, "rb") as f:
        data = tomllib.load(f)
    if "secret_key" in data:
        return data["secret_key"]
    return Keypair.from_mnemonic_phrase(data["seed_phrase"]).secret


class Mcp:
    def __init__(self, env):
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
        return result.get("isError", False), result["content"][0]["text"]

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=5)


def step(mcp, label, name, arguments, expect_error=False):
    is_error, text = mcp.tool(name, arguments)
    print(f"[{label}] {'REJECTED' if is_error else 'OK'}: {text}", file=sys.stderr)
    if is_error != expect_error:
        raise SystemExit(f"step {label}: expected error={expect_error}, got: {text}")
    return text if is_error else json.loads(text)


def main():
    from stellar_sdk import Asset, Keypair, Network

    secret = load_secret()
    owner = Keypair.from_secret(secret).public_key
    vendor = Keypair.random()
    token = Asset.native().contract_id(Network.TESTNET_NETWORK_PASSPHRASE)
    print(f"owner/agent {owner}\nvendor {vendor.public_key}\ntoken {token}",
          file=sys.stderr)

    # Fund the vendor so it exists on testnet before receiving payment.
    # requests honours the proxy env and sends a real User-Agent;
    # bare urllib gets a 403 from friendbot's edge.
    import requests

    resp = requests.get("https://friendbot.stellar.org/",
                        params={"addr": vendor.public_key}, timeout=60)
    print(f"friendbot: HTTP {resp.status_code}", file=sys.stderr)
    resp.raise_for_status()

    env = dict(os.environ, AGENTBRAKE_CONTRACT_ID=CONTRACT_ID,
               AGENTBRAKE_SECRET=secret)
    mcp = Mcp(env)
    out = {"contract_id": CONTRACT_ID, "owner": owner,
           "vendor": vendor.public_key, "token": token}
    try:
        mcp.call("initialize")
        created = step(mcp, "1. create budget 10 XLM, per-tx 1 XLM",
                       "create_task_budget", {
                           "owner": owner, "agent": owner, "token": token,
                           "total_cap": 10 * STROOP, "per_tx_cap": STROOP,
                           "allowlist": [vendor.public_key],
                           "expires_at": int(time.time()) + 3600})
        out["create"] = created
        budget_id = int(created["return_value"])
        out["budget_id"] = budget_id

        out["pay"] = step(mcp, "2. pay vendor 0.4 XLM (inside every brake)",
                          "pay_invoice", {"budget_id": budget_id,
                                          "to": vendor.public_key,
                                          "amount": 4 * STROOP // 10})
        out["over_cap_rejection"] = step(
            mcp, "3. pay vendor 2 XLM (over per-tx cap, must reject)",
            "pay_invoice", {"budget_id": budget_id, "to": vendor.public_key,
                            "amount": 2 * STROOP}, expect_error=True)
        out["get_budget"] = step(mcp, "4. read budget back", "get_budget",
                                 {"budget_id": budget_id})
        out["close"] = step(mcp, "5. close budget, refund remainder",
                            "close_budget", {"budget_id": budget_id})
    finally:
        mcp.close()
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
