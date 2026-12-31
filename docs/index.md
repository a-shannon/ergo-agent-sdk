# 🤖⛓️ ergo-agent SDK

> **Give any LLM agent the power to interact with the Ergo blockchain.**

---

## What is ergo-agent-sdk?

**ergo-agent-sdk** reads wallet balances and prices, builds native transactions, and offers agent tool schemas. Spectrum execution, SigmaUSD mint and redeem, and Rosen bridging are unavailable in 0.3.3.

## Install

```bash
pip install "ergo-agent-sdk==0.3.3"
```

## 5-Line Quickstart

```python
from ergo_agent import ErgoNode, Wallet
from ergo_agent.tools import ErgoToolkit

node = ErgoNode()
wallet = Wallet.read_only("9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By")
toolkit = ErgoToolkit(node=node, wallet=wallet)

print(toolkit.get_erg_price())       # -> {"erg_usd": 0.31, "source": "Ergo Oracle Pool v2", ...}
print(toolkit.get_wallet_balance())  # -> {"address": "9i...", "erg": 1.2345, "erg_nanoerg": 1234500000, "tokens": [...], "summary": "ERG: 1.2345"}
```

That's it. No node required, no wallet keys, no setup. The public Explorer API is used by default.

## Key Features

| Feature | Description |
|---|---|
| 🔍 **Read-only queries** | Balance, price, mempool — no keys needed |
| 💱 **DEX data** | Read-only Spectrum swap quotes |
| 📊 **Oracle prices** | Live ERG/USD from Oracle Pool v2 |
| 🔧 **LLM-ready** | OpenAI, Anthropic, and LangChain tool schemas |
| 🛡️ **Safety layer** | Per-tx limits, daily caps, rate limiting, contract whitelist |
| 🔑 **Wallet signing** | Sign transactions via Ergo node wallet API |

## Next Steps

- [**Getting Started**](getting-started.md) — detailed setup for all three modes (read-only, node wallet, LLM agent)
- [**Tutorial: Hello, Ergo!**](tutorial.md) — step-by-step walkthrough from zero to a working agent
- [**Architecture**](architecture.md) — how the SDK is structured and how Ergo's eUTXO model works
- [**API Reference**](api-reference.md) — complete reference for all classes and methods
