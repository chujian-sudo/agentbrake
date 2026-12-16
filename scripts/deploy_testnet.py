#!/usr/bin/env python3
"""Deploy AgentBrake to Stellar testnet.

Why Python instead of `stellar contract deploy`: the stellar CLI does not
read the proxy environment variables in this dev environment, while
requests (used by stellar-sdk) does. Testnet only — the identity used here
is a throwaway testnet account created for this hackathon.

Usage:
    stellar contract build
    pip install stellar-sdk
    python3 scripts/deploy_testnet.py [--identity agentbrake-throwaway]

Prints one JSON object: wasm_hash, upload_tx, contract_id, create_tx.
The secret is read from the stellar CLI identity file and never printed.
"""
import argparse
import hashlib
import json
import os
import sys
import time
import tomllib

from stellar_sdk import Address, Keypair, Network, SorobanServer, TransactionBuilder, scval, xdr
from stellar_sdk.soroban_rpc import GetTransactionStatus

RPC_URL = "https://soroban-testnet.stellar.org"
WASM_PATH = "target/wasm32v1-none/release/agentbrake.wasm"


def load_keypair(identity: str) -> Keypair:
    path = os.path.expanduser(f"~/.config/stellar/identity/{identity}.toml")
    with open(path, "rb") as f:
        data = tomllib.load(f)
    if "seed_phrase" in data:
        return Keypair.from_mnemonic_phrase(data["seed_phrase"])
    if "secret_key" in data:
        return Keypair.from_secret(data["secret_key"])
    raise SystemExit(f"identity file {path} has neither seed_phrase nor secret_key")


def submit(server: SorobanServer, kp: Keypair, build) -> tuple[str, object]:
    account = server.load_account(kp.public_key)
    tx = (
        build(
            TransactionBuilder(
                source_account=account,
                network_passphrase=Network.TESTNET_NETWORK_PASSPHRASE,
                base_fee=100,
            )
        )
        .set_timeout(300)
        .build()
    )
    prepared = server.prepare_transaction(tx)
    prepared.sign(kp)
    sent = server.send_transaction(prepared)
    if sent.status.value == "ERROR":
        raise SystemExit(f"send failed: {sent}")
    for _ in range(60):
        got = server.get_transaction(sent.hash)
        if got.status == GetTransactionStatus.SUCCESS:
            return sent.hash, got
        if got.status == GetTransactionStatus.FAILED:
            raise SystemExit(f"tx {sent.hash} failed: {got}")
        time.sleep(2)
    raise SystemExit(f"tx {sent.hash} not confirmed in time")


def return_value(got) -> object:
    meta = xdr.TransactionMeta.from_xdr(got.result_meta_xdr)
    soroban_meta = meta.v3.soroban_meta if meta.v3 else meta.v4.soroban_meta
    return scval.to_native(soroban_meta.return_value)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--identity", default="agentbrake-throwaway")
    ap.add_argument("--wasm", default=WASM_PATH)
    args = ap.parse_args()

    kp = load_keypair(args.identity)
    with open(args.wasm, "rb") as f:
        wasm = f.read()
    wasm_hash = hashlib.sha256(wasm).digest()

    server = SorobanServer(RPC_URL)
    print(f"deployer {kp.public_key}", file=sys.stderr)
    print(f"wasm {len(wasm)} bytes sha256 {wasm_hash.hex()}", file=sys.stderr)

    upload_tx, _ = submit(
        server, kp, lambda b: b.append_upload_contract_wasm_op(wasm)
    )
    create_tx, got = submit(
        server,
        kp,
        lambda b: b.append_create_contract_op(
            wasm_id=wasm_hash, address=Address(kp.public_key)
        ),
    )
    contract_id = return_value(got)
    if isinstance(contract_id, Address):
        contract_id = contract_id.address
    print(
        json.dumps(
            {
                "wasm_hash": wasm_hash.hex(),
                "upload_tx": upload_tx,
                "contract_id": str(contract_id),
                "create_tx": create_tx,
                "deployer": kp.public_key,
                "network": "testnet",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
