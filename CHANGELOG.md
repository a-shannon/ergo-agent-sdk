Upgrade to 0.3.3; versions 0.2.0, 0.2.1 and 0.3.0 are withdrawn.

# Changelog

## 0.3.3 - not released yet

- `get_transaction_status` returns `"pending"` with `block_id` and `inclusion_height` (never `"not_found"`) when a transaction is included in the newest block at 0 confirmations, eliminating a one-block `not_found` window between mempool and 1 confirmation.
- `get_erg_price` raises `ErgoNodeError` (and `execute_tool("get_erg_price", {})` returns `{"error": ...}`) when both the on-chain oracle and Spectrum DEX fail or return a non-positive price, instead of returning `0.0`.
- `get_wallet_balance` now includes exact integer `erg_nanoerg` alongside `erg`, and `get_safety_status` rounds `daily_erg_spent` and `daily_erg_remaining` to 9 decimals (exact to 1 nanoERG).
- A negative `inclusionHeight` from the server is ignored, so such a transaction is no longer reported as `"confirmed"`.
- The README documents the four read tools that contact third-party public APIs (`api.spectrum.fi`, `api.tokenjay.app`, `api.llama.fi`), `SafetyViolation` on refused direct sends, `block_id`/`inclusion_height` status fields, and `node.get_balance(address).erg_nanoerg`.

## 0.3.2 - 2026-12-31

- `send_funds` sends exactly the amount that was asked. Before, 271 of the 9,999 amounts from 0.001 to 9.999 ERG arrived with one nanoERG less, for example 2.01 ERG, and a shop which checks the amount could refuse them.
- A payment counts for the limits before it is sent. When the answer of the node gets lost, `SubmissionUnknown` names the transaction that has to be checked before the next payment.
- A wallet can pay several times within one block. Before, the second payment was refused as a double spend until the first was in a block.
- `SafetyConfig(state_file=...)` keeps the day and hour counters when the program restarts, and several programs can share them.
- Two payments at the same moment can not pass the limits together.
- `get_transaction` returns the block, the height and the confirmations. The new tool `get_transaction_status` says whether a payment is in a block.
- OpenAI, Anthropic and LangChain get the same ten tools. `execute_tool` also accepts the JSON text of a model. The LangChain tools return errors and refused payments as JSON text like `execute_tool`; in 0.3.1 they raised.
- The README says how to use testnet or a private network, how to restrict the receivers and what the calls return.

## 0.3.1 - 2026-12-30

- Spectrum swap execution, SigmaUSD mint and redeem, and Rosen bridging are unavailable until their transactions are verified. The SigmaUSD receiver was a placeholder.
- The experimental pool client, privacy helpers, agent tools, examples and white paper were removed because they used mock contract bytes.
- `allowed_contracts=None` now raises an error. Pass `[]` only when unrestricted destinations are intended. The default list is now `["wallet"]`.
- Explicit receiver lists must include the wallet's own address for `mint_token`. Sends to an address on a different network are refused.
- Misleading bank and bridge constants were removed. The verified SigmaUSD oracle NFT constant remains.
- Balance and box reads now use the configured Explorer; signing and transaction submission use the user's node. The Explorer sees addresses used in reads.
- Read-only Spectrum quote and oracle fallback calls now reach the adapter instead of failing before a request.
- Package links, installation examples and the source archive contents were corrected.

If you used a SigmaUSD, Rosen or Spectrum action from versions 0.2.0 through 0.3.0 in live mode, review those transactions and their outputs. Those versions also sent a configured node API key to public servers, so anyone who used such a key should change it.

Known limits: the ERG caps exclude the 0.0011 ERG miner fee and token amounts. Spectrum quotes use a fixed 0.0 price-impact estimate and do not read pool reserves.
