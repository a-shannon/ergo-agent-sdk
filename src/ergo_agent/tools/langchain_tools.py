"""LangChain tool wrappers for ErgoToolkit."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ergo_agent.tools.toolkit import ErgoToolkit


def build_langchain_tools(toolkit: ErgoToolkit) -> list[Any]:
    """
    Return a list of LangChain BaseTool instances.
    Requires: pip install ergo-agent-sdk[langchain]
    """
    try:
        from langchain_core.tools import tool as lc_tool
    except ImportError:
        raise ImportError(
            "LangChain integration requires the 'langchain' extra (langchain-core>=0.2.0)."
        ) from None

    @lc_tool
    def get_wallet_balance() -> str:
        """Get the current ERG and token balance of the agent's Ergo wallet."""
        return toolkit.execute_tool("get_wallet_balance", {})

    @lc_tool
    def get_erg_price() -> str:
        """Get the current ERG/USD price from the Ergo Oracle Pool (on-chain)."""
        return toolkit.execute_tool("get_erg_price", {})

    @lc_tool
    def get_swap_quote(
        token_in: str,
        token_out: str,
        amount_erg: float | None = None,
        amount_token: int | None = None,
    ) -> str:
        """
        Get a Spectrum DEX swap quote without executing it.
        token_in: input token symbol (e.g. 'ERG', 'SigUSD')
        token_out: output token symbol
        amount_erg: amount in ERG if token_in is ERG
        amount_token: raw token amount if token_in is a token
        """
        return toolkit.execute_tool(
            "get_swap_quote",
            {
                "token_in": token_in,
                "token_out": token_out,
                "amount_erg": amount_erg if amount_erg and amount_erg > 0 else None,
                "amount_token": amount_token,
            },
        )

    @lc_tool
    def send_funds(to: str, amount_erg: float, tokens: dict[str, int] | None = None) -> str:
        """
        Send ERG and optionally multiple tokens to an Ergo address.
        to: destination address
        amount_erg: amount to send in ERG
        tokens: optional dict mapping token IDs to amounts
        After the error 'submission_unknown', check get_transaction_status before you pay again.
        """
        return toolkit.execute_tool(
            "send_funds", {"to": to, "amount_erg": amount_erg, "tokens": tokens}
        )

    @lc_tool
    def get_mempool_status() -> str:
        """Check for pending (unconfirmed) transactions from this wallet."""
        return toolkit.execute_tool("get_mempool_status", {})

    @lc_tool
    def get_transaction_status(tx_id: str) -> str:
        """
        Check whether a transaction of this wallet is in a block.
        tx_id: transaction ID from send_funds
        """
        return toolkit.execute_tool("get_transaction_status", {"tx_id": tx_id})

    @lc_tool
    def get_safety_status() -> str:
        """Get current safety limits: remaining daily budget and rate limit status."""
        return toolkit.execute_tool("get_safety_status", {})

    @lc_tool
    def get_sigmausd_state() -> str:
        """Get the current State of the SigmaUSD Protocol (reserve ratio and prices)."""
        return toolkit.execute_tool("get_sigmausd_state", {})

    @lc_tool
    def get_rosen_bridge_status() -> str:
        """Get the current global TVL and supported chains of the Rosen Bridge."""
        return toolkit.execute_tool("get_rosen_bridge_status", {})

    @lc_tool
    def mint_token(name: str, description: str, amount: int, decimals: int) -> str:
        """
        Mint a new native Ergo token (EIP-004 compliant).
        name: Name of the new token (e.g. 'AgentCoin')
        description: Short description of the token
        amount: Total integer supply to mint
        decimals: Number of decimal places (e.g. 0 for NFTs, 4 for standard)
        """
        return toolkit.execute_tool(
            "mint_token",
            {"name": name, "description": description, "amount": amount, "decimals": decimals},
        )

    return [
        get_wallet_balance,
        get_erg_price,
        get_swap_quote,
        send_funds,
        get_mempool_status,
        get_transaction_status,
        get_safety_status,
        get_sigmausd_state,
        get_rosen_bridge_status,
        mint_token,
    ]
