# ergo-agent-sdk

Python tools for reading Ergo data, building native transactions, and exposing selected actions to AI agents.

## Install

```bash
pip install "ergo-agent-sdk==0.3.3"
```

Install a framework extra only if you use it, for example `pip install "ergo-agent-sdk[langchain]==0.3.3"`.

## Read-only quick start

```python
from ergo_agent import ErgoNode, Wallet
from ergo_agent.tools import ErgoToolkit

node = ErgoNode()
wallet = Wallet.read_only("9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By")
toolkit = ErgoToolkit(node=node, wallet=wallet)

balance = toolkit.get_wallet_balance()  # includes exact "erg_nanoerg"
price = toolkit.get_erg_price()
quote = toolkit.get_swap_quote(token_in="ERG", token_out="SigUSD", amount_erg=1.0)
```

These calls read public data and need a network connection when run. Four read tools contact third-party public APIs even when `ErgoNode` points to a private network: `get_erg_price` (falls back to `api.spectrum.fi` whenever the on-chain oracle price cannot be read or is not a positive number), `get_swap_quote` (`api.spectrum.fi`), `get_sigmausd_state` (`api.tokenjay.app`), and `get_rosen_bridge_status` (`api.llama.fi`). To read another address's exact balance in nanoERG, use `node.get_balance(address).erg_nanoerg`.

## Node wallet quick start

Use an address controlled by your unlocked node wallet. The address below shows the required format; replace it with your own.

```python
from ergo_agent import ErgoNode, Wallet
from ergo_agent.tools import ErgoToolkit, SafetyConfig

node = ErgoNode(
    node_url="http://your-node:9053",
    api_key="your-key",
    explorer_url="https://api.ergoplatform.com",  # the default, for mainnet only
)
wallet = Wallet.from_node_wallet("9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By")
toolkit = ErgoToolkit(
    node=node,
    wallet=wallet,
    safety=SafetyConfig(
        max_erg_per_tx=5.0,
        max_erg_per_day=50.0,
        allowed_contracts=[wallet.address],
        rate_limit_per_hour=20,
        state_file="agent-limits.json",
    ),
)

payment = toolkit.send_funds(to=wallet.address, amount_erg=1.5)
status = toolkit.get_transaction_status(payment["tx_id"])
print(status["status"], status["confirmations"], status.get("block_id"), status.get("inclusion_height"))
```

This example sends ERG back to the wallet's own address. It requires a funded, unlocked node wallet and submits a transaction when run.

- **`explorer_url`**: balances and boxes are read from this Explorer, which sees your addresses. Your node signs, submits, and is queried for its own pending transactions when building consecutive payments. The default knows mainnet only. For testnet use `https://api-testnet.ergoplatform.com`, for a private network your own Explorer.
- **`allowed_contracts`** is the list of receivers. With `["9f..."]` payments go only to this address, and the change returns to your wallet. Without this setting every valid P2PK wallet address is allowed, with `[]` every address. `mint_token` pays to your own wallet, so its address has to be in the list. `rate_limit_per_hour` defaults to `20` and may be omitted.
- **Refused direct calls**: `toolkit.send_funds` and `toolkit.mint_token` raise `SafetyViolation` (import from `ergo_agent.tools`) when a limit or receiver rule blocks a payment.
- **`state_file`** keeps the counters for the day and the hour. Without it they start at zero when the program restarts. Programs which pay from the same wallet should use the same file: then they share the limits, also when two of them pay at the same moment. A second file with the ending `.lock` appears next to it.
- **Several payments within one block** work: the next one spends the change of the one that still waits. Money from others can be spent when it is in a block. If the first is lost, the later ones are lost with it, so check each of them.
- **Confirmations and no clear answer from the node**: `get_transaction_status` returns `"pending"` (with `block_id` and `inclusion_height` once included in the latest block at 0 confirmations), `"confirmed"` at 1 or more confirmations, or `"not_found"` (which does not prove a transaction was never sent; check again before retrying). If the node gives no clear answer to `send_funds`, it raises `SubmissionUnknown` (import from `ergo_agent.core`) with the `tx_id`, and the payment counts for the limits. It may be on its way, so check `get_transaction_status` before you pay again.

## Agent tools

```python
openai_tools = toolkit.to_openai_tools()
anthropic_tools = toolkit.to_anthropic_tools()
```

For LangChain, install `pip install "ergo-agent-sdk[langchain]==0.3.3"` first:

```python
langchain_tools = toolkit.to_langchain_tools()
```

Pass each call of the model to `execute_tool`. It takes the arguments as a dict or as the JSON text that OpenAI returns, and it returns JSON text. Errors and refused payments come back as `{"error": ...}`.

```python
result = toolkit.execute_tool("get_wallet_balance", {})
```

| Action | Behavior |
| --- | --- |
| `get_wallet_balance`, `get_erg_price`, `get_swap_quote` | Read balances, oracle price, or an estimated Spectrum quote |
| `get_transaction_status` | Say whether a payment is in a block, with the number of confirmations |
| `get_mempool_status`, `get_safety_status` | Read pending transactions or current safety counters |
| `get_sigmausd_state`, `get_rosen_bridge_status` | Read protocol or bridge status |
| `send_funds`, `mint_token` | Build, sign and submit a native transaction in live mode |

Spectrum swap execution, SigmaUSD minting and redemption, and Rosen bridging are unavailable. Their methods raise an error before building a transaction. The read-only quote and status methods remain.

`ErgoToolkit` checks `send_funds` and `mint_token` through `SafetyConfig` before signing. These limits count ERG sent, not the 0.0011 ERG miner fee or tokens. Change below 0.001 ERG without tokens is added to the fee when the other boxes of the wallet can not raise it to 0.001 ERG. Direct `TransactionBuilder` calls do not use `SafetyConfig`.

Source and issues: [a-shannon/ergo-agent-sdk](https://github.com/a-shannon/ergo-agent-sdk).
