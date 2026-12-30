# ergo-agent-sdk

Python tools for reading Ergo data, building native transactions, and exposing selected actions to AI agents.

## Install

```bash
pip install "ergo-agent-sdk==0.3.1"
```

Install a framework extra only if you use it, for example `pip install "ergo-agent-sdk[langchain]==0.3.1"`.

## Read-only quick start

```python
from ergo_agent import ErgoNode, Wallet
from ergo_agent.tools import ErgoToolkit

node = ErgoNode()
wallet = Wallet.read_only("9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By")
toolkit = ErgoToolkit(node=node, wallet=wallet)

balance = toolkit.get_wallet_balance()
price = toolkit.get_erg_price()
quote = toolkit.get_swap_quote(token_in="ERG", token_out="SigUSD", amount_erg=1.0)
```

These three calls read public data. They need a network connection when run.

## Node wallet quick start

Use an address controlled by your unlocked node wallet. The address below shows the required format; replace it with your own.

```python
from ergo_agent import ErgoNode, Wallet
from ergo_agent.tools import ErgoToolkit, SafetyConfig

node = ErgoNode(node_url="http://your-node:9053", api_key="your-key")
wallet = Wallet.from_node_wallet("9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By")
toolkit = ErgoToolkit(
    node=node,
    wallet=wallet,
    safety=SafetyConfig(
        max_erg_per_tx=5.0,
        max_erg_per_day=50.0,
        allowed_contracts=["wallet", wallet.address],
        rate_limit_per_hour=20,
    ),
)

toolkit.send_funds(to=wallet.address, amount_erg=1.5)
```

This example sends ERG back to the wallet's own address. It requires a funded, unlocked node wallet and submits a transaction when run. Token minting also pays to `wallet.address`, so include that address when using an explicit receiver list.

Balance and box reads use the configured Explorer, which sees queried addresses; signing and submission use your node.

## Agent tools

```python
openai_tools = toolkit.to_openai_tools()
anthropic_tools = toolkit.to_anthropic_tools()
```

For LangChain, install `pip install "ergo-agent-sdk[langchain]==0.3.1"` first:

```python
langchain_tools = toolkit.to_langchain_tools()
```

`execute_tool(name, arguments)` dispatches the SDK's supported tool names.

| Action | Behavior |
| --- | --- |
| `get_wallet_balance`, `get_erg_price`, `get_swap_quote` | Read balances, oracle price, or an estimated Spectrum quote |
| `get_mempool_status`, `get_safety_status` | Read pending transactions or current safety counters |
| `get_sigmausd_state`, `get_rosen_bridge_status` | Read protocol or bridge status |
| `send_funds`, `mint_token` | Build, sign and submit a native transaction in live mode |

Spectrum swap execution, SigmaUSD minting and redemption, and Rosen bridging are unavailable. Their methods raise an error before building a transaction. The read-only quote and status methods remain.

`ErgoToolkit` checks `send_funds` and `mint_token` through `SafetyConfig` before signing. These limits count ERG sent, not the 0.0011 ERG miner fee or tokens. Direct `TransactionBuilder` calls do not use `SafetyConfig`.

The default receiver list permits valid P2PK wallet addresses. Add exact receiver addresses to restrict sends, or use `[]` to leave destinations unrestricted.

Source and issues: [a-shannon/ergo-agent-sdk](https://github.com/a-shannon/ergo-agent-sdk).
