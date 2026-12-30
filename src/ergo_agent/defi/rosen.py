"""Read-only Rosen Bridge status and an explicit refusal for unsupported locks."""

from typing import Any

import httpx

from ergo_agent.core.node import ErgoNode


class RosenBridge:
    """Read Rosen Bridge status. Lock transaction construction is unavailable."""

    API_URL = "https://api.llama.fi/protocol/rosen-bridge"

    def __init__(self, node: ErgoNode = None):
        self.node = node or ErgoNode()
        self.client = httpx.Client(timeout=15.0)

    def get_bridge_status(self) -> dict[str, Any]:
        """Fetch the Rosen Bridge status and total value locked."""
        try:
            response = self.client.get(self.API_URL)
            response.raise_for_status()
            data = response.json()
            chain_tvls = data.get("currentChainTvls", {})
            return {
                "name": data.get("name"),
                "description": data.get("description"),
                "global_tvl_usd": sum(chain_tvls.values()),
                "supported_chains": ["Cardano", "Bitcoin", "Ethereum"],
                "chain_tvls_usd": chain_tvls,
                "url": data.get("url"),
            }
        except Exception as exc:
            raise ValueError(f"Failed to fetch Rosen Bridge status: {exc}") from exc

    def build_bridge_tx(
        self, to_chain: str, to_address: str, amount_erg: float,
        tokens: dict[str, int], wallet: Any
    ) -> dict[str, Any]:
        """Refuse the unsupported bridge lock transaction."""
        raise RuntimeError(
            "Rosen bridging is unavailable: the receiver address and lock registers are invalid. "
            "Use get_bridge_status() for read-only status, or use the Rosen Bridge app."
        )
