# Getting Started

This guide gets you from zero to your first Ergo query in under 2 minutes.

---

## Installation

These examples use this repository's current source.

```bash
git clone https://github.com/a-shannon/ergo-agent-sdk.git
cd ergo-agent-sdk
pip install -e ".[ergo-lib]"
```

For LLM framework integration, install the extras you need:

=== "OpenAI"

    ```bash
    pip install -e ".[ergo-lib,openai]"
    ```

=== "Anthropic"

    ```bash
    pip install -e ".[ergo-lib,anthropic]"
    ```

=== "LangChain"

    ```bash
    pip install -e ".[ergo-lib,langchain]"
    ```

=== "All"

    ```bash
    pip install -e ".[all]"
    ```

---

## Mode 1: Read-Only (no wallet)

Perfect for price bots, portfolio trackers, and exploration.

```python
from ergo_agent import ErgoNode, Wallet
from ergo_agent.tools import ErgoToolkit

node = ErgoNode()  # uses public API — no node required
wallet = Wallet.read_only("9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By")
toolkit = ErgoToolkit(node=node, wallet=wallet)

# Check balance
balance = toolkit.get_wallet_balance()
print(balance)

# Get live ERG/USD price
price = toolkit.get_erg_price()
print(price)
```

!!! note "No API key needed"
    The SDK uses the public `api.ergoplatform.com` by default. Rate limits are generous for development use.

---

## Mode 2: Node Wallet (transactions enabled)

For sending ERG and signing native transactions. Swap execution is unavailable.

```python
from ergo_agent import ErgoNode, Wallet
from ergo_agent.tools import ErgoToolkit, SafetyConfig

# Connect to your own Ergo node
node = ErgoNode(node_url="http://localhost:9053", api_key="your-api-key")
wallet = Wallet.from_node_wallet("9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By")  # use your unlocked node wallet address

toolkit = ErgoToolkit(
    node=node,
    wallet=wallet,
    safety=SafetyConfig(
        max_erg_per_tx=5.0,       # hard cap per transaction
        max_erg_per_day=50.0,     # rolling 24h limit
        allowed_contracts=["privacy_pool", wallet.address],
        rate_limit_per_hour=20,   # max 20 actions/hour
    ),
)

# Send ERG (passes through safety checks)
result = toolkit.send_funds(to=wallet.address, amount_erg=1.5)
```

!!! warning "Node required"
    Transaction signing requires connecting to an Ergo node with the wallet API unlocked. See the [Ergo node setup guide](https://docs.ergoplatform.com/node/install/) for instructions.

With the default protocol-only `allowed_contracts` list, valid P2PK wallet
addresses are allowed. Add receiver addresses to restrict wallet sends to those
exact addresses. P2S and P2SH contract addresses require exact listing. An
empty list leaves destinations unrestricted.
Token minting pays to the wallet itself, so an explicit receiver list must include the wallet's address.
The amount limits count ERG only: the amounts of tokens are not limited.

---

## Mode 3: LLM Agent Integration

Connect any LLM to the Ergo blockchain with tool/function calling.

=== "OpenAI"

    ```python
    from ergo_agent import ErgoNode, Wallet
    from ergo_agent.tools import ErgoToolkit

    node = ErgoNode()
    wallet = Wallet.read_only("9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By")
    toolkit = ErgoToolkit(node=node, wallet=wallet)

    # Generate OpenAI function-calling tool definitions
    tools = toolkit.to_openai_tools()
    # Pass `tools` to your OpenAI chat completion call
    ```

=== "Anthropic"

    ```python
    tools = toolkit.to_anthropic_tools()
    # Pass `tools` to your Anthropic messages call
    ```

=== "LangChain"

    ```python
    lc_tools = toolkit.to_langchain_tools()
    # Use with LangChain's AgentExecutor or create_tool_calling_agent
    ```

When the LLM calls a tool, execute it:

```python
result = toolkit.execute_tool("get_erg_price", {})
# Returns JSON string: {"erg_usd": 0.31, "source": "oracle_pool_v2"}
```

---

## What's Next?

- [**Tutorial: Hello, Ergo!**](tutorial.md) — build a complete price-checking agent step by step
- [**Architecture**](architecture.md) — understand the SDK layers and Ergo's eUTXO model
- [**API Reference**](api-reference.md) — look up any class or method
