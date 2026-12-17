# AgentBrake — a brake pedal for AI-agent payments on Stellar

**One line:** AI agents got wallets in 2026 (x402 / MPP-style machine payments),
but they never got a brake. AgentBrake is a Soroban task-budget vault: an agent
can only pay inside the total cap, per-transaction cap, recipient allowlist and
expiry its owner set on-chain. Anything outside is rejected by the contract,
and every accepted payment emits an on-chain receipt event.

Built for **Stellar Hacks: Full Orbit** (submission window
2026-12-15 00:00 – 2026-12-30 04:00 Beijing time). All work in this repo was
done inside the submission window; testnet only, no real funds.

## How it maps to the judging criteria

| Criterion | Where it lives |
| --- | --- |
| Working product (30) | Soroban vault contract in `contracts/agentbrake`, unit tests, testnet deployment recorded in `DEPLOYMENT.md`, one-command dry-run demo (`scripts/demo_dry_run.py`) |
| Innovation (25) | The missing risk-control layer for agent wallets: budget + allowlist + expiry enforced by the contract, not by trusting the agent's prompt |
| Market fit (25) | Any MCP-capable agent can call the vault through the MCP tools (`create_task_budget`, `pay_invoice`, `get_budget`, `close_budget`) |
| Code quality (20) | Minimal contract (one vault, four checks), typed errors, tests covering every rejection path |

## How it works

1. **Owner creates a task budget** — `create_budget(owner, agent, token,
   total_cap, per_tx_cap, allowlist, expires_at)`. The full `total_cap` is
   escrowed into the contract up front, so the agent can never spend money
   that was not explicitly fenced off for this task.
2. **Agent pays** — `pay(budget_id, to, amount)`. The contract checks, in
   order: budget not expired → recipient on the allowlist → amount within
   the per-transaction cap → cumulative spend within the total cap. Only
   then does it transfer and emit a `receipt` event
   `(budget_id, to, amount, spent_total)`.
3. **Rejection is on-chain too** — a payment that fails any check reverts
   with a typed error (`Expired`, `NotAllowlisted`, `PerTxCapExceeded`,
   `TotalCapExceeded`); the failed transaction itself is the rejection
   record, and no funds move.
4. **Owner reclaims** — `close_budget(budget_id)` returns the unspent
   remainder to the owner and seals the budget.

## Run it

```bash
python3 scripts/demo_dry_run.py   # one-command demo: drives the MCP server
                                  # end to end, dry-run, nothing on-chain
cargo test                        # contract unit tests (all brake checks)
stellar contract build            # build the wasm
# deploy against testnet: see DEPLOYMENT.md
```

## Roadmap / status

- [x] Soroban vault contract + unit tests (7 tests: happy path + receipt,
      all four rejections, refund-on-close, invalid config)
- [x] Testnet deployment (2026-12-16) — contract
      `CBNCGK7HJFIYBNYNW42FN3JSV74VV3ZZXCCHFKADS46AOUPYJTYULKLT` on Stellar
      testnet; upload/create tx hashes and explorer link in `DEPLOYMENT.md`
- [x] MCP server (`mcp/agentbrake_mcp.py`, stdlib-only stdio):
      `create_task_budget`, `pay_invoice`, `get_budget`, `close_budget`.
      Dry-run by default (validates + shows the exact contract call);
      live testnet submission once `AGENTBRAKE_CONTRACT_ID` and
      `AGENTBRAKE_SECRET` are set and `stellar-sdk` is installed.
      Protocol + validation tested locally; contract is deployed and the
      live demo has run end to end on testnet (tx hashes in
      `DEPLOYMENT.md`).
- [x] One-command dry-run demo (`scripts/demo_dry_run.py`): create budget →
      in-budget payment → invalid payment rejected before any tx → read
      back → close, driven through the MCP server exactly as an agent would
- [x] Same demo live on testnet against the deployed contract —
      `scripts/demo_live.py` ran 2026-12-17: escrowed 10 testnet XLM,
      paid a friendbot-funded vendor 0.4 XLM, over-cap 2 XLM payment
      rejected by the contract, closed and refunded 9.6 XLM; every tx
      hash is recorded in `DEPLOYMENT.md`

## Layout

```
contracts/agentbrake/   Soroban vault contract (Rust)
mcp/agentbrake_mcp.py   MCP server exposing the vault to agents
scripts/demo_dry_run.py one-command dry-run demo through the MCP server
scripts/demo_live.py    same demo live on testnet (needs stellar-sdk)
DEPLOYMENT.md           testnet contract ID / tx hashes / how to verify
```
