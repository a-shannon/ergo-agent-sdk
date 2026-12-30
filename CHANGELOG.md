Upgrade to 0.3.1; versions 0.2.0, 0.2.1 and 0.3.0 are withdrawn.

# Changelog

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
