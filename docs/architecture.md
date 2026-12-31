# Architecture

## SDK Layers

The SDK is organized into three layers. Each layer only depends on the one below it.

```mermaid
graph TB
    A["🤖 tools/<br/>ErgoToolkit, SafetyConfig<br/>OpenAI / Anthropic / LangChain schemas"] --> B
    B["💱 defi/<br/>OracleReader, SpectrumDEX"] --> C
    C["⛓️ core/<br/>ErgoNode, Wallet, TransactionBuilder, Address"]
    
    style A fill:#7c3aed,color:#fff
    style B fill:#f59e0b,color:#000
    style C fill:#10b981,color:#fff
```

### Core Layer (`ergo_agent.core`)

The foundation. Handles all direct blockchain interaction.

| Class | Purpose |
|---|---|
| `ErgoNode` | REST client for the Explorer API and node API |
| `Wallet` | Address management and transaction signing |
| `TransactionBuilder` | UTXO selection, fee calculation, change handling |
| `address` | Base58 validation, ErgoTree derivation, checksum verification |
| `models` | Data classes: `Box`, `Balance`, `Token`, `Transaction`, `SwapQuote` |

### DeFi Layer (`ergo_agent.defi`)

Protocol-specific adapters built on top of core.

| Class | Purpose |
|---|---|
| `OracleReader` | Reads ERG/USD price from Oracle Pool v2 |
| `SpectrumDEX` | Markets and swap quotes; order construction is unavailable |

### Tools Layer (`ergo_agent.tools`)

The AI-facing interface. Wraps everything into LLM-compatible tool calls.

| Class | Purpose |
|---|---|
| `ErgoToolkit` | Tool schemas and `execute_tool()` dispatch |
| `SafetyConfig` | Per-tx limits, daily caps, rate limiting, contract whitelist |
| `to_openai_tools()` | OpenAI function-calling schema |
| `to_anthropic_tools()` | Anthropic tool use schema |
| `to_langchain_tools()` | LangChain `@tool` wrappers |

---

## How Ergo's eUTXO Model Works

!!! info "For developers coming from EVM"
    If you're used to Ethereum, Ergo's model is fundamentally different. This section explains the key concepts.

### Boxes, Not Accounts

Ergo doesn't have accounts with balances. Instead, it uses **boxes** (enhanced UTXOs):

```mermaid
graph LR
    subgraph "Transaction"
        direction LR
        I1["📦 Input Box<br/>5 ERG"] --> TX["🔄 Tx"]
        TX --> O1["📦 Output Box 1<br/>3 ERG → recipient"]
        TX --> O2["📦 Output Box 2<br/>1.999 ERG → change"]
        TX --> O3["📦 Output Box 3<br/>0.001 ERG → fee"]
    end
```

- **Input boxes** are consumed (destroyed) by the transaction
- **Output boxes** are created by the transaction
- The sum of inputs must equal the sum of outputs (conservation)
- Your "balance" is the sum of all unspent boxes at your address

### What Makes Ergo Boxes Special

Unlike Bitcoin UTXOs, Ergo boxes have:

| Feature | Description |
|---|---|
| **ErgoTree** | A script (compiled ErgoScript) that defines spending conditions |
| **Registers R0–R9** | Typed data storage — R0 is value, R1 is script, R4–R9 are custom |
| **Tokens** | Each box can hold multiple tokens alongside ERG |
| **Creation height** | Block height when the box was created |

This is why the SDK has a `TransactionBuilder` — constructing a transaction means selecting input boxes, creating output boxes, and handling change.

### How the SDK Handles This

```mermaid
sequenceDiagram
    participant Agent as LLM Agent
    participant Toolkit as ErgoToolkit
    participant Builder as TransactionBuilder
    participant Node as ErgoNode

    Agent->>Toolkit: send_funds(to=wallet.address, amount_erg=1.5)
    Toolkit->>Toolkit: SafetyConfig.validate()
    Toolkit->>Node: get_unspent_boxes(address)
    Node-->>Toolkit: [Box, Box, Box, ...]
    Toolkit->>Builder: send(to, amount_erg)
    Builder->>Builder: Select inputs (greedy)
    Builder->>Builder: Create output + change + fee
    Builder-->>Toolkit: unsigned_tx dict
    Toolkit->>Node: submit_transaction(tx)
    Node-->>Agent: tx_id
```

`ErgoToolkit.send_funds()` selects inputs, counts the payment for the limits, submits it and returns a dict with the `tx_id`. When the node gives no clear answer it raises `SubmissionUnknown`: check `get_transaction_status(tx_id)` before you pay again.

---

## Safety Architecture

```mermaid
graph LR
    A["Agent calls<br/>send_funds()"] --> B{"SafetyConfig"}
    B -->|"✅ passes"| C["Execute"]
    B -->|"❌ per-tx limit"| D["SafetyViolation"]
    B -->|"❌ daily limit"| D
    B -->|"❌ rate limit"| D
    B -->|"❌ contract not whitelisted"| D
```

`ErgoToolkit` checks `send_funds` and `mint_token` through `SafetyConfig` before signing. Direct `TransactionBuilder` calls do not use `SafetyConfig`.

| Guard | Default | Purpose |
|---|---|---|
| `max_erg_per_tx` | 10 ERG | Limit ERG sent in one toolkit action |
| `max_erg_per_day` | 50 ERG | Limit recorded ERG sent in 24 hours |
| `rate_limit_per_hour` | 20 | Limit toolkit actions per hour |
| `state_file` | None | Keep the counters in this file. Without it they start at zero after a restart |
| `allowed_contracts` | `["wallet"]` | Permit valid P2PK receivers; exact addresses restrict sends |
| `dry_run` | `False` | Return a preview without signing or submitting |

The ERG limits do not count the 0.0011 ERG miner fee or tokens. Change below 0.001 ERG without tokens is added to the fee when the other boxes of the wallet can not raise it to 0.001 ERG.
