# Changelog

## 0.3.1 - 2026-12-30

- Disabled Spectrum swap execution because its bundled order tree is incomplete.
- Disabled SigmaUSD mint and redeem because the placeholder receiver can be spent by anyone.
- Disabled Rosen bridging because its receiver address and lock register format are invalid.
- Removed the experimental pool client, privacy helpers, agent tools, examples and white paper. They depended on mock contract bytes and did not provide a working pool.
- Restricted explicit receiver lists to exact matches and corrected the package links and quick start.

If you used a SigmaUSD, Rosen or Spectrum action from versions 0.2.0 through 0.3.0 in live mode, review those transactions and their outputs.
Older versions also sent the node API key to public servers, so anyone who used a key with those versions should change it.

Known limit: Spectrum quotes use a fixed 0.0 price-impact estimate and do not read pool reserves.
