"""Read-only SigmaUSD bank data and explicit refusals for unsupported actions."""

from typing import Any

import httpx

from ergo_agent.core.node import ErgoNode


class SigmaUSD:
    """Read SigmaUSD bank state and prices. Mint and redeem are unavailable."""

    TOKENJAY_API_URL = "https://api.tokenjay.app"
    SIGUSD_TOKEN_ID = "03faf2cb329f2e90d6d23b58d91bbb6c046aa143261cc21f52fbe2824bfcbf04"
    SIGRSV_TOKEN_ID = "003bd19d0187117f130b62e1bcab0939929ff5c7709f843c5c4dd158949285d0"
    ORACLE_NFT_ID = "011d3364de07e5a26f0c4eef0852cddb387039a921b7154ef3cab22c6eda887f"

    def __init__(self, node: ErgoNode = None):
        self.node = node or ErgoNode()
        self.client = httpx.Client(timeout=15.0)

    def get_bank_state(self) -> dict[str, Any]:
        """Fetch reserve ratio and SigUSD and SigRSV prices."""
        try:
            response = self.client.get(f"{self.TOKENJAY_API_URL}/ageusd/info")
            response.raise_for_status()
            data = response.json()
            return {
                "reserve_ratio_percent": data.get("reserveRatio", 0),
                "sigusd_price_nanoerg": data.get("sigUsdPrice", 0),
                "sigusd_price_erg": data.get("sigUsdPrice", 0) / 1e9,
                "sigrsv_price_nanoerg": data.get("sigRsvPrice", 0),
                "sigrsv_price_erg": data.get("sigRsvPrice", 0) / 1e9,
                "status": "Healthy" if 400 <= data.get("reserveRatio", 0) <= 800 else "Warning (Minting restricted)",
            }
        except Exception as exc:
            raise Exception(f"Failed to fetch SigmaUSD bank state: {exc}") from exc

    def build_mint_sigusd_tx(self, amount_sigusd: int, wallet: Any) -> dict[str, Any]:
        """Refuse the unsupported SigUSD mint transaction."""
        raise RuntimeError(
            "SigmaUSD minting is unavailable: the placeholder receiver is spendable by anyone. "
            "Use get_bank_state() for read-only state, or use the SigmaUSD app."
        )

    def build_mint_sigrsv_tx(self, amount_sigrsv: int, wallet: Any) -> dict[str, Any]:
        """Refuse the unsupported SigRSV mint transaction."""
        raise RuntimeError(
            "SigmaUSD minting is unavailable: the placeholder receiver is spendable by anyone. "
            "Use get_bank_state() for read-only state, or use the SigmaUSD app."
        )

    def build_redeem_sigusd_tx(self, amount_sigusd: int, wallet: Any) -> dict[str, Any]:
        """Refuse the unsupported SigUSD redemption transaction."""
        raise RuntimeError(
            "SigmaUSD redemption is unavailable: the placeholder receiver is spendable by anyone. "
            "Use get_bank_state() for read-only state, or use the SigmaUSD app."
        )

    def build_redeem_sigrsv_tx(self, amount_sigrsv: int, wallet: Any) -> dict[str, Any]:
        """Refuse the unsupported SigRSV redemption transaction."""
        raise RuntimeError(
            "SigmaUSD redemption is unavailable: the placeholder receiver is spendable by anyone. "
            "Use get_bank_state() for read-only state, or use the SigmaUSD app."
        )
