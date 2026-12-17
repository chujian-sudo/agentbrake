# Deployment

Network: **Stellar testnet only** (no mainnet, no real funds).

## Deployed (2026-12-16)

- Contract ID: `CBNCGK7HJFIYBNYNW42FN3JSV74VV3ZZXCCHFKADS46AOUPYJTYULKLT`
- Wasm hash: `f1d7ceedfd50a9cefd9418bcc1967579dfe886eb1af8479a60b7a4ae10fb0562`
- Upload tx: `6a381c43394c0dc6ab8f95c43c2e04d1d5af9e96e29231992562fe526c8cb765`
- Create tx: `7574938a7e52bcfe3dde5e2543f72a38b71d5905fa298e4f2cea248bda10395f`
- Explorer: https://stellar.expert/explorer/testnet/contract/CBNCGK7HJFIYBNYNW42FN3JSV74VV3ZZXCCHFKADS46AOUPYJTYULKLT

## Build details

- Wasm: `target/wasm32v1-none/release/agentbrake.wasm`, 7,674 bytes
  optimized, exports `create_budget`, `pay`, `close_budget`, `get_budget`
  (soroban-sdk 30.0.0, stellar CLI 30.0.1).
- Deployer (testnet throwaway, funded with 10,000 testnet XLM):
  `GDW2S4PMMI5GWIG4YIW64XM6WQVO6YLR7CJQIKNEHKVY2357O42A3GSX`
- Deployment went through `scripts/deploy_testnet.py` (stellar-sdk /
  requests), because the stellar CLI does not read the proxy environment
  variables in the dev environment.

## Live demo run (2026-12-17)

`scripts/demo_live.py` drove the MCP server against the deployed
contract on testnet: escrow 10 XLM (per-tx cap 1 XLM, one allowlisted
friendbot-funded vendor), pay 0.4 XLM, over-cap 2 XLM payment rejected
by the contract, read the budget back, close and refund 9.6 XLM.

- create_budget tx: `3d23e596c314c11ed84f0760b048c991caa3eb5eb9821759aac3b2fccbc43af2`
- pay tx: `8ba74bb95fd8d403f63afe816314ab5b6291901474a76fdbbab0c6ed86f4ab46`
- get_budget tx: `37acb9c7a0b3ccc8dbe684444c0cae22e58c765f25819b34fe22ca379172d05b`
- close_budget tx: `153735541634698d6ea08dd23390fb40a5f4186e9f2bdcafdedfd079fa41ba6b`

## Redeploy

```bash
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
stellar contract build
pip install stellar-sdk
python3 scripts/deploy_testnet.py
```

It prints `wasm_hash`, `upload_tx`, `contract_id`, `create_tx` as JSON.
Verify the contract ID on https://stellar.expert/explorer/testnet before
claiming a deployment anywhere.
