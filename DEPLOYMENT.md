# Deployment

Network: **Stellar testnet only** (no mainnet, no real funds).

## Status: deployment pending network approval (2026-12-15)

The contract builds and all unit tests pass locally, but the actual testnet
deployment has **not** happened yet:

- Wasm built: `target/wasm32v1-none/release/agentbrake.wasm`,
  7,674 bytes optimized, exports `create_budget`, `pay`, `close_budget`,
  `get_budget` (soroban-sdk 30.0.0, stellar CLI 30.0.1).
- Deployer (testnet throwaway, funded with 10,000 testnet XLM, verified via
  Horizon on 2026-12-15):
  `GDW2S4PMMI5GWIG4YIW64XM6WQVO6YLR7CJQIKNEHKVY2357O42A3GSX`
- Blocker: in this dev environment, POST requests to the Soroban RPC
  (`https://soroban-testnet.stellar.org/`) require a human network-approval
  card. The card was raised on 2026-12-15 00:13 Beijing time and had not
  been approved when this was written, so no upload/create transaction has
  been sent. GET requests (Horizon) work fine.
- The stellar CLI does not read the proxy environment variables here, so
  deployment goes through `scripts/deploy_testnet.py` (stellar-sdk /
  requests, which does honor the proxy).

## To deploy (once the approval card is approved)

```bash
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
stellar contract build
pip install stellar-sdk
python3 scripts/deploy_testnet.py
```

It prints `wasm_hash`, `upload_tx`, `contract_id`, `create_tx` as JSON.
Record them below and verify on https://stellar.expert/explorer/testnet
(search the contract ID) before claiming deployment anywhere.

## Record

- Contract ID: _pending_
- Upload tx: _pending_
- Create tx: _pending_
- Wasm hash: _pending_

## Deployed (2026-12-16)

- Contract ID: `CBNCGK7HJFIYBNYNW42FN3JSV74VV3ZZXCCHFKADS46AOUPYJTYULKLT`
- Wasm hash: `f1d7ceedfd50a9cefd9418bcc1967579dfe886eb1af8479a60b7a4ae10fb0562`
- Upload tx: `6a381c43394c0dc6ab8f95c43c2e04d1d5af9e96e29231992562fe526c8cb765`
- Create tx: `7574938a7e52bcfe3dde5e2543f72a38b71d5905fa298e4f2cea248bda10395f`
- Network: Stellar testnet. Explorer: https://stellar.expert/explorer/testnet/contract/CBNCGK7HJFIYBNYNW42FN3JSV74VV3ZZXCCHFKADS46AOUPYJTYULKLT
