# 🤖⛓️ ergo-agent SDK

> **Give any LLM agent the power to interact with the Ergo blockchain.**

---

## What is ergo-agent?

**ergo-agent-sdk** is an open-source Python SDK for reading Ergo balances and prices, getting swap quotes, and preparing native transfers. Spectrum swaps, SigmaUSD mint and redeem, and Rosen bridging are unavailable until their transaction formats and receivers are verified.

## Install

These examples use this repository's current source.

```bash
git clone https://github.com/a-shannon/ergo-agent-sdk.git
cd ergo-agent-sdk
pip install -e ".[ergo-lib]"
```

## 5-Line Quickstart

```python
from ergo_agent import ErgoNode, Wallet
from ergo_agent.tools import ErgoToolkit

node = ErgoNode()
wallet = Wallet.read_only("9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By")
toolkit = ErgoToolkit(node=node, wallet=wallet)

print(toolkit.get_erg_price())    # → {"erg_usd": 0.31, "source": "oracle_pool_v2"}
print(toolkit.get_wallet_balance())  # → {"erg": "1.2345", "tokens": [...]}
```

That's it. No node required, no wallet keys, no setup. The public Explorer API is used by default.

## Key Features

| Feature | Description |
|---|---|
| 🔍 **Read-only queries** | Balance, price, mempool — no keys needed |
| 💱 **Spectrum DEX** | Read-only swap quotes |
| 🏦 **SigmaUSD Stablecoins** | Read-only bank state |
| 🌉 **Rosen Bridge** | Read-only bridge status |
| 🏛️ **DAO Treasuries** | Draft proposals and execute multi-sig actions |
| 📊 **Oracle prices** | Live ERG/USD from Oracle Pool v2 |
| 🔒 **Privacy Pools** | Deposit, withdraw, and monitor ring-signature privacy pools |
| 🔧 **LLM-ready** | OpenAI, Anthropic, and LangChain schemas |
| 🛡️ **Safety layer** | Per-tx limits, daily caps, protocol and exact receiver allowlists |
| 🔑 **Wallet signing** | Sign transactions via Ergo node wallet API |

## Next Steps

- [**Getting Started**](getting-started.md) — detailed setup for all three modes (read-only, node wallet, LLM agent)
- [**Tutorial: Hello, Ergo!**](tutorial.md) — step-by-step walkthrough from zero to a working agent
- [**Architecture**](architecture.md) — how the SDK is structured and how Ergo's eUTXO model works
- [**API Reference**](api-reference.md) — complete reference for all classes and methods
- [**Privacy Pools**](privacy-pool-guide.md) — deposit, withdraw, and monitor ring-signature privacy pools
