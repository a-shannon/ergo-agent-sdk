"""
ErgoToolkit: the main entry point for AI agents.

This class wraps all Ergo capabilities into a unified interface that:
1. Exposes clean Python methods for all agent actions
2. Validates every action against SafetyConfig rules
3. Generates tool schemas for OpenAI, Anthropic, and LangChain

Usage:
    from ergo_agent import ErgoNode, Wallet
    from ergo_agent.tools import ErgoToolkit, SafetyConfig

    node = ErgoNode()
    wallet = Wallet.read_only("9f...")
    toolkit = ErgoToolkit(node, wallet)

    price = toolkit.get_erg_price()
    balance = toolkit.get_wallet_balance()

    # For LLM integration:
    tools = toolkit.to_openai_tools()    # list of OpenAI tool dicts
    tools = toolkit.to_anthropic_tools() # list of Anthropic tool dicts
    tools = toolkit.to_langchain_tools() # list of LangChain BaseTool
"""

from __future__ import annotations

import json
import logging
import math
from typing import Any

from ergo_agent.core.address import is_mainnet_address, validate_address
from ergo_agent.core.node import ErgoNode, ErgoNodeError, SubmissionUnknown
from ergo_agent.core.wallet import Wallet
from ergo_agent.defi.oracle import OracleReader
from ergo_agent.defi.rosen import RosenBridge
from ergo_agent.defi.sigmausd import SigmaUSD
from ergo_agent.defi.spectrum import SpectrumDEX
from ergo_agent.tools.safety import SafetyConfig, SafetyViolation

logger = logging.getLogger("ergo_agent.toolkit")


class ErgoToolkit:
    """
    Unified AI agent toolkit for the Ergo blockchain.

    All methods are safe to call directly from an LLM's tool-calling loop.
    Every state-changing action is validated by the SafetyConfig before execution.
    """

    def __init__(
        self,
        node: ErgoNode,
        wallet: Wallet,
        safety: SafetyConfig | None = None,
    ) -> None:
        self._node = node
        self._wallet = wallet
        self._safety = safety or SafetyConfig()
        self._oracle = OracleReader(node)
        self._spectrum = SpectrumDEX(node)
        self._sigmausd = SigmaUSD(node)
        self._rosen = RosenBridge(node)

    # ------------------------------------------------------------------
    # Read-only actions (no safety checks needed)
    # ------------------------------------------------------------------

    def get_wallet_balance(self) -> dict[str, Any]:
        """
        Get the current ERG and token balance of the agent's wallet.

        Returns:
            dict with 'erg' (float), 'erg_nanoerg' (int), 'tokens' (list), and 'summary' (str)
        """
        balance = self._node.get_balance(self._wallet.address)
        return {
            "address": balance.address,
            "erg": balance.erg,
            "erg_nanoerg": balance.erg_nanoerg,
            "tokens": [
                {
                    "token_id": t.token_id,
                    "name": t.name or "Unknown",
                    "amount": t.amount_display,
                }
                for t in balance.tokens
            ],
            "summary": balance.to_agent_summary(),
        }

    def get_erg_price(self) -> dict[str, Any]:
        """
        Get the current ERG/USD price from the Ergo Oracle Pool, falling back to Spectrum DEX.

        Returns:
            dict with 'erg_usd' (float) and 'source' (str)
        """
        try:
            price = self._oracle.get_erg_usd_price()
            if (
                isinstance(price, bool)
                or not isinstance(price, (int, float))
                or not math.isfinite(price)
                or round(price, 4) <= 0
            ):
                raise ValueError(f"Invalid oracle price: {price!r}")
            return {
                "erg_usd": round(price, 4),
                "source": "Ergo Oracle Pool v2",
                "note": "On-chain oracle: live price from independent oracle operators",
            }
        except Exception as e:
            # Fallback to DEX spot price
            try:
                dex_price = self._spectrum.get_erg_price_in_sigusd()
            except Exception as dex_err:
                raise ErgoNodeError(
                    f"Could not read ERG/USD price from oracle ({e}) or Spectrum DEX ({dex_err})."
                ) from dex_err
            if (
                isinstance(dex_price, bool)
                or not isinstance(dex_price, (int, float))
                or not math.isfinite(dex_price)
                or round(dex_price, 4) <= 0
            ):
                raise ErgoNodeError(
                    f"Could not read ERG/USD price from oracle ({e}) or Spectrum DEX."
                ) from e
            return {
                "erg_usd": round(dex_price, 4),
                "source": "Spectrum DEX spot price",
                "note": f"Oracle unavailable ({e}), using DEX spot price instead.",
            }

    def get_swap_quote(
        self,
        token_in: str,
        token_out: str,
        amount_erg: float | None = None,
        amount_token: int | None = None,
    ) -> dict[str, Any]:
        """
        Get a swap quote from Spectrum DEX without executing it.

        Args:
            token_in: Input token (e.g. "ERG", "SigUSD")
            token_out: Output token (e.g. "SigUSD", "ERG")
            amount_erg: Amount in ERG if token_in is ERG
            amount_token: Raw token amount if token_in is a token

        Returns:
            dict with expected output, price impact, and fee info
        """
        quote = self._spectrum.get_quote(token_in, token_out, amount_erg, amount_token)
        return {
            "token_in": token_in,
            "token_in_amount": amount_erg or amount_token,
            "token_out": token_out,
            "token_out_amount": quote.token_out_amount,
            "price": quote.price,
            "price_impact_pct": quote.price_impact_pct,
            "fee_pct": quote.fee_pct,
            "warning": "HIGH PRICE IMPACT" if quote.price_impact_pct > 2.0 else None,
        }

    def get_mempool_status(self) -> dict[str, Any]:
        """
        Check for pending transactions from this wallet.

        Returns:
            dict with pending transaction count and tx IDs
        """
        pending = self._node.get_mempool_transactions(self._wallet.address)
        return {
            "pending_count": len(pending),
            "pending_tx_ids": [tx.get("id", "") for tx in pending],
        }

    def get_transaction_status(self, tx_id: str) -> dict[str, Any]:
        """
        Check whether a transaction of this wallet is in a block.

        Args:
            tx_id: Transaction ID, for example from send_funds()

        Returns:
            dict with 'status' ("confirmed", "pending" or "not_found"), 'confirmations',
            and (when included in a block) 'block_id' and 'inclusion_height'
        """
        for _ in range(2):  # the transaction can get into a block between the two questions
            try:
                tx = self._node.get_transaction(tx_id)
                if tx.tx_id and tx.tx_id != tx_id:
                    raise ErgoNodeError(f"Transaction ID mismatch: expected {tx_id}, got {tx.tx_id}")
                if tx.confirmed and tx.tx_id == tx_id:
                    return {
                        "tx_id": tx_id,
                        "status": "confirmed",
                        "confirmations": tx.confirmations,
                        "inclusion_height": tx.inclusion_height,
                        "block_id": tx.block_id,
                    }
                if (
                    tx.tx_id == tx_id
                    and tx.block_id
                    and type(tx.inclusion_height) is int
                    and tx.inclusion_height >= 0
                ):
                    return {
                        "tx_id": tx_id,
                        "status": "pending",
                        "confirmations": 0,
                        "inclusion_height": tx.inclusion_height,
                        "block_id": tx.block_id,
                        "note": "Included in the latest block at 0 confirmations; wait for at least 1 confirmation.",
                    }
            except ErgoNodeError as e:
                if e.status_code != 404:
                    raise
            if tx_id in self.get_mempool_status()["pending_tx_ids"]:
                return {"tx_id": tx_id, "status": "pending", "confirmations": 0}
        return {
            "tx_id": tx_id,
            "status": "not_found",
            "confirmations": 0,
            "note": "This does not prove that it was not sent. Check again before you pay again.",
        }

    def get_safety_status(self) -> dict[str, Any]:
        """
        Get current safety limits and usage status.

        Returns:
            dict with remaining daily budget, rate limit status, etc.
        """
        return self._safety.get_status()

    def get_sigmausd_state(self) -> dict[str, Any]:
        """
        Get the current state of the SigmaUSD Protocol (AgeUSD).
        Returns Reserve Ratio and minting prices for SigUSD/SigRSV.
        """
        return self._sigmausd.get_bank_state()

    def get_rosen_bridge_status(self) -> dict[str, Any]:
        """
        Get the current Total Value Locked (TVL) and supported chains for Rosen Bridge.
        """
        return self._rosen.get_bridge_status()

    # ------------------------------------------------------------------
    # State-changing actions (validated by safety layer)
    # ------------------------------------------------------------------

    def _submit(self, signed_tx: dict[str, Any], erg_spent: float, to: str) -> str:
        """
        Check the limits again and count the payment before it is sent, so that neither a payment
        at the same moment nor a lost answer can hide it from the limits.
        """
        recorded_at = self._safety.reserve(erg_spent, to)
        try:
            return self._node.submit_transaction(signed_tx)
        except SubmissionUnknown:
            raise
        except Exception:
            self._safety.forget_action(recorded_at, erg_spent)
            raise

    def send_funds(self, to: str, amount_erg: float, tokens: dict[str, int] | None = None) -> dict[str, Any]:
        """
        Send ERG and optionally multiple tokens to an address.

        Args:
            to: Destination Ergo address
            amount_erg: Amount to send in ERG
            tokens: Optional dict mapping token IDs to amounts

        Returns:
            dict with tx_id (or dry_run confirmation)
        """
        tokens = {} if tokens is None else tokens
        if not isinstance(tokens, dict):
            raise ValueError("tokens must be a dict mapping token IDs to positive integers.")
        for token_id, amt in tokens.items():
            if not isinstance(token_id, str) or not token_id.strip():
                raise ValueError("Token ID must be a non-empty string.")
            if type(amt) is not int or amt <= 0:
                raise ValueError(f"Token amount for {token_id} must be a positive integer.")
        self._safety.validate_rate_limit()
        self._safety.validate_send(amount_erg, to)
        validate_address(to)
        if is_mainnet_address(to) != is_mainnet_address(self._wallet.address):
            raise SafetyViolation("Recipient and wallet addresses use different networks.")

        if self._safety.dry_run:
            logger.info(f"[DRY RUN] Would send {amount_erg} ERG and {len(tokens)} tokens to {to}")
            return {"status": "dry_run", "would_send_erg": amount_erg, "would_send_tokens": tokens, "to": to}

        if self._wallet.read_only:
            return {"status": "error", "message": "Wallet is read-only — cannot send transactions."}

        from ergo_agent.core.builder import TransactionBuilder
        tx = TransactionBuilder(self._node, self._wallet).send_funds(to, amount_erg, tokens).build()
        signed = self._wallet.sign_transaction(tx, self._node)
        tx_id = self._submit(signed, amount_erg, to)
        logger.info(f"Sent {amount_erg} ERG and {len(tokens)} tokens to {to} — tx: {tx_id}")
        return {"status": "submitted", "tx_id": tx_id, "amount_erg": amount_erg, "tokens": tokens, "to": to}

    def swap_erg_for_token(
        self,
        token_out: str,
        amount_erg: float,
        max_slippage_pct: float = 1.0,
    ) -> dict[str, Any]:
        """Refuse unsupported Spectrum swap execution."""
        raise RuntimeError(
            "Spectrum swaps are unavailable: the bundled order ErgoTree is truncated. "
            "Use get_swap_quote() for read-only quotes, or use the Spectrum app."
        )

    def mint_token(self, name: str, description: str, amount: int, decimals: int) -> dict[str, Any]:
        """
        Mint a new native Ergo token (EIP-004 compliant).

        Args:
            name: Token name (e.g. "MyToken")
            description: Token description
            amount: Total supply to mint
            decimals: Number of decimal places (e.g. 0 for NFTs, 4 for fungible)

        Returns:
            dict with tx_id and the computed new token_id
        """
        if type(amount) is not int or amount <= 0:
            raise ValueError("Minted token amount must be a positive integer.")
        if type(decimals) is not int or decimals < 0:
            raise ValueError("Token decimals must be a non-negative integer.")
        self._safety.validate_rate_limit()
        # Minting requires basic box minimum
        from ergo_agent.core.builder import MIN_BOX_VALUE_NANOERG, NANOERG_PER_ERG
        self._safety.validate_send(MIN_BOX_VALUE_NANOERG / NANOERG_PER_ERG, self._wallet.address)

        if self._safety.dry_run:
            logger.info(f"[DRY RUN] Would mint token '{name}' (supply {amount})")
            return {
                "status": "dry_run",
                "name": name,
                "amount": amount,
                "decimals": decimals
            }

        if self._wallet.read_only:
            return {"status": "error", "message": "Wallet is read-only -- cannot mint."}

        from ergo_agent.core.builder import TransactionBuilder
        tx = TransactionBuilder(self._node, self._wallet).mint_token(
            name=name, description=description, amount=amount, decimals=decimals
        ).build()

        signed = self._wallet.sign_transaction(tx, self._node)
        tx_id = self._submit(signed, MIN_BOX_VALUE_NANOERG / NANOERG_PER_ERG, self._wallet.address)

        # In Ergo, token ID is exactly the first input's boxId
        new_token_id = tx["inputs"][0]["boxId"]

        logger.info(f"Minted token '{name}' (ID: {new_token_id}) -- tx: {tx_id}")
        return {
            "status": "submitted",
            "tx_id": tx_id,
            "token_id": new_token_id,
            "name": name,
            "amount": amount
        }


    def bridge_assets(
        self,
        to_chain: str,
        to_address: str,
        amount_erg: float = 0.0,
        tokens: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        """Refuse unsupported Rosen bridge locks."""
        raise RuntimeError(
            "Rosen bridging is unavailable: the receiver address and lock registers are invalid. "
            "Use get_rosen_bridge_status() for read-only status, or use the Rosen Bridge app."
        )

    def mint_sigusd(self, amount_sigusd: int) -> dict[str, Any]:
        """Refuse unsupported SigUSD minting."""
        raise RuntimeError(
            "SigmaUSD minting is unavailable: the placeholder receiver is spendable by anyone. "
            "Use get_sigmausd_state() for read-only state, or use the SigmaUSD app."
        )

    def redeem_sigusd(self, amount_sigusd: int) -> dict[str, Any]:
        """Refuse unsupported SigUSD redemption."""
        raise RuntimeError(
            "SigmaUSD redemption is unavailable: the placeholder receiver is spendable by anyone. "
            "Use get_sigmausd_state() for read-only state, or use the SigmaUSD app."
        )

    def mint_sigmrsv(self, amount_sigrsv: int) -> dict[str, Any]:
        """Refuse unsupported SigRSV minting."""
        raise RuntimeError(
            "SigmaUSD minting is unavailable: the placeholder receiver is spendable by anyone. "
            "Use get_sigmausd_state() for read-only state, or use the SigmaUSD app."
        )

    def redeem_sigmrsv(self, amount_sigrsv: int) -> dict[str, Any]:
        """Refuse unsupported SigRSV redemption."""
        raise RuntimeError(
            "SigmaUSD redemption is unavailable: the placeholder receiver is spendable by anyone. "
            "Use get_sigmausd_state() for read-only state, or use the SigmaUSD app."
        )

    def create_treasury_proposal(self, treasury_address: str, target_address: str, amount_erg: float, description: str) -> dict[str, Any]:
        """Refuse the unverified governance proposal path."""
        raise RuntimeError(
            "Treasury proposals are unavailable: the SDK has no verified governance contract. "
            "Use a validated DAO-specific client for proposals."
        )



    # ------------------------------------------------------------------
    # Tool schema generators
    # ------------------------------------------------------------------

    def to_openai_tools(self) -> list[dict[str, Any]]:
        """Generate OpenAI function-calling tool definitions."""
        from ergo_agent.tools.openai_tools import build_openai_tools
        return build_openai_tools(self)

    def to_anthropic_tools(self) -> list[dict[str, Any]]:
        """Generate Anthropic tool-use definitions."""
        from ergo_agent.tools.anthropic_tools import build_anthropic_tools
        return build_anthropic_tools(self)

    def to_langchain_tools(self) -> list[Any]:
        """Generate LangChain BaseTool instances."""
        from ergo_agent.tools.langchain_tools import build_langchain_tools
        return build_langchain_tools(self)

    def execute_tool(self, tool_name: str, tool_input: dict[str, Any] | str | None = None) -> str:
        """
        Execute a tool by name with given inputs.
        Used by LLM frameworks to dispatch tool calls.

        Args:
            tool_name: Name from to_openai_tools(), to_anthropic_tools() or to_langchain_tools()
            tool_input: The arguments as a dict, or as the JSON text that a model returns

        Returns:
            str: JSON-encoded result
        """
        tool_map = {
            "get_wallet_balance": lambda _: self.get_wallet_balance(),
            "get_erg_price": lambda _: self.get_erg_price(),
            "get_swap_quote": lambda i: self.get_swap_quote(**i),
            "get_mempool_status": lambda _: self.get_mempool_status(),
            "get_transaction_status": lambda i: self.get_transaction_status(**i),
            "get_safety_status": lambda _: self.get_safety_status(),
            "get_sigmausd_state": lambda _: self.get_sigmausd_state(),
            "get_rosen_bridge_status": lambda _: self.get_rosen_bridge_status(),
            "send_funds": lambda i: self.send_funds(**i),
            "mint_token": lambda i: self.mint_token(**i),
        }

        fn = tool_map.get(tool_name)
        if not fn:
            return json.dumps({"error": f"Unknown tool: {tool_name}"})

        try:
            if isinstance(tool_input, str):
                tool_input = json.loads(tool_input or "{}")
            result = fn(tool_input)
            return json.dumps(result, indent=2)
        except SafetyViolation as e:
            logger.warning(f"Safety violation on {tool_name}: {e}")
            return json.dumps({"error": "safety_violation", "message": str(e)})
        except SubmissionUnknown as e:
            logger.error(f"Tool {tool_name}: {e}")
            return json.dumps({"error": "submission_unknown", "tx_id": e.tx_id, "message": str(e)})
        except Exception as e:
            logger.error(f"Tool {tool_name} failed: {e}")
            return json.dumps({"error": str(e)})
