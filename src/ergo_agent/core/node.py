"""
ErgoNode: REST client for the Ergo public node API and Explorer API.

Docs: https://api.ergoplatform.com/api/v1/docs/
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

import httpx

from ergo_agent.core.address import address_to_ergo_tree
from ergo_agent.core.models import NANOERG_PER_ERG, Balance, Box, Token, Transaction

# Public mainnet endpoints
PUBLIC_NODE_URL = "https://api.ergoplatform.com"
PUBLIC_EXPLORER_URL = "https://api.ergoplatform.com"
_PUBLIC_NODE_HOSTS = frozenset({
    "api.ergoplatform.com", "api-testnet.ergoplatform.com", "node.ergo.watch",
})

# Token name registry — common well-known tokens
_KNOWN_TOKENS: dict[str, tuple[str, int]] = {
    "03faf2cb329f2e90d6d23b58d91bbb6c046aa143261cc21f52fbe2824bfcbf04": ("SigUSD", 2),
    "003bd19d0187117f130b62e1bcab0939929ff5c7709f843c5c4dd158949285d0": ("SigRSV", 0),
    "d71693c49a84fbbecd4908c94813b46514b18b67a99952dc1e6e4791556de413": ("ERG-USD-Oracle", 0),
}


_HEX_CHARS = frozenset("0123456789abcdefABCDEF")


def _is_tx_id(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in _HEX_CHARS for c in value)


class ErgoNodeError(Exception):
    """Raised when the Ergo Node API returns an error."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class SubmissionUnknown(ErgoNodeError):
    """The node gave no clear answer, so the transaction may be on its way."""

    def __init__(self, tx_id: str, reason: str) -> None:
        super().__init__(
            f"No clear answer from the node ({reason}). Transaction {tx_id} may be on its way: "
            "check it before you pay again."
        )
        self.tx_id = tx_id


class ErgoNode:
    """
    Synchronous client for the Ergo blockchain.
    Uses the public Explorer API by default — no node required.

    Usage:
        node = ErgoNode()  # uses public API
        node = ErgoNode(node_url="http://localhost:9053", api_key="secret")
    """

    def __init__(
        self,
        node_url: str = PUBLIC_NODE_URL,
        explorer_url: str = PUBLIC_EXPLORER_URL,
        api_key: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.node_url = node_url.rstrip("/")
        self.explorer_url = explorer_url.rstrip("/")
        self._api_key = api_key
        self._client = httpx.Client(
            headers={"Content-Type": "application/json"}, timeout=timeout,
            follow_redirects=False,
        )

    def _node_host(self) -> str:
        """Normalize the configured host before deciding where a key may go."""
        try:
            return (urlsplit(self.node_url).hostname or "").rstrip(".").lower()
        except ValueError:
            return ""

    def _is_own_node(self) -> bool:
        return bool(self._node_host()) and self._node_host() not in _PUBLIC_NODE_HOSTS

    def _node_headers(self) -> dict[str, str]:
        """Use the configured key only for the user's own node endpoint."""
        if self._api_key and self._is_own_node():
            return {"api_key": self._api_key}
        return {}

    # ------------------------------------------------------------------
    # Chain info
    # ------------------------------------------------------------------

    def get_height(self) -> int:
        """Return current blockchain height."""
        data = self._get("/api/v1/networkState")
        return int(data["height"])

    def get_network_info(self) -> dict[str, Any]:
        """Return full network state info."""
        return self._get("/api/v1/networkState")

    # ------------------------------------------------------------------
    # Balance & boxes
    # ------------------------------------------------------------------

    def get_balance(self, address: str) -> Balance:
        """
        Return the ERG and token balance for an address.

        Returns:
            Balance: structured balance with ERG float and token list.
        """
        data = self._get(f"/api/v1/addresses/{address}/balance/total")
        erg_nano = int(data["confirmed"]["nanoErgs"])

        tokens: list[Token] = []
        for t in data["confirmed"].get("tokens", []):
            token_id = t["tokenId"]
            name, decimals = _KNOWN_TOKENS.get(token_id, (t.get("name"), t.get("decimals", 0)))
            tokens.append(Token(
                token_id=token_id,
                amount=int(t["amount"]),
                name=name,
                decimals=decimals or 0,
            ))

        return Balance(
            address=address,
            erg=erg_nano / NANOERG_PER_ERG,
            erg_nanoerg=erg_nano,
            tokens=tokens,
        )

    def get_unspent_boxes(self, address: str, limit: int = 50, offset: int = 0) -> list[Box]:
        """Return unspent boxes (UTXOs) for an address."""
        query = f"limit={limit}" if offset == 0 else f"offset={offset}&limit={limit}"
        data = self._get(f"/api/v1/boxes/unspent/byAddress/{address}?{query}")
        if not isinstance(data, dict) or not isinstance(data.get("items", []), list):
            raise ErgoNodeError("Unexpected unspent boxes response from Explorer.")
        return [self._parse_box(b) for b in data.get("items", [])]

    def get_spendable_boxes(self, address: str, limit: int = 50) -> list[Box]:
        """
        Return the boxes that an address can spend now.

        Your own node also knows the payments which still wait for a block. Their inputs are
        left out and their change is added, so a wallet can pay several times within one block.
        Money from others counts when it is in a block: until then they can take it back.
        """
        page_size = max(1, limit)
        boxes: dict[str, Box] = {}
        offset = 0
        while True:
            page = (
                self.get_unspent_boxes(address, limit=page_size)
                if offset == 0
                else self.get_unspent_boxes(address, limit=page_size, offset=offset)
            )
            added = 0
            for b in page:
                if b.box_id not in boxes:
                    boxes[b.box_id] = b
                    added += 1
            if len(page) < page_size or added == 0:
                break
            offset += len(page)

        if self._is_own_node():
            tree = address_to_ergo_tree(address)
            response = self._client.post(
                f"{self.node_url}/transactions/unconfirmed/byErgoTree?limit=100",
                json=tree, headers=self._node_headers(),
            )
            if response.status_code == 200:
                try:
                    waiting = response.json()
                except ValueError as e:
                    raise ErgoNodeError("Unreadable unconfirmed transactions response from node.") from e
                if not isinstance(waiting, list):
                    raise ErgoNodeError("Unexpected unconfirmed transactions response from node.")
            else:
                waiting = []
            parsed_waiting: list[tuple[list[dict[str, Any]], set[str]]] = []
            for tx in waiting:
                if (
                    not isinstance(tx, dict)
                    or not isinstance(tx.get("inputs"), list)
                    or not tx["inputs"]
                    or not isinstance(tx.get("outputs"), list)
                    or not all(
                        isinstance(i, dict) and isinstance(i.get("boxId"), str) and bool(i["boxId"])
                        for i in tx["inputs"]
                    )
                    or not all(isinstance(o, dict) for o in tx["outputs"])
                ):
                    raise ErgoNodeError("Unexpected unconfirmed transaction entry from node.")
                outputs = [o for o in tx["outputs"] if o.get("ergoTree") == tree]
                inputs = {i["boxId"] for i in tx["inputs"]}
                parsed_waiting.append((outputs, inputs))
            trusted = set(boxes)
            changed = True
            while changed:
                changed = False
                for outputs, inputs in parsed_waiting:
                    if inputs and inputs <= trusted:  # only chains funded solely by our trusted boxes
                        for output in outputs:
                            try:
                                change = self._parse_box(output).model_copy(update={"confirmed": False})
                            except (KeyError, TypeError, ValueError) as e:
                                raise ErgoNodeError("Malformed unconfirmed output box from node.") from e
                            if change.box_id not in trusted:
                                trusted.add(change.box_id)
                                boxes.setdefault(change.box_id, change)
                                changed = True
            all_spent = set().union(*(inputs for _, inputs in parsed_waiting)) if parsed_waiting else set()
            for box_id in all_spent:
                boxes.pop(box_id, None)
        return list(boxes.values())

    def get_box_by_id(self, box_id: str) -> Box:
        """Return a specific box by ID."""
        data = self._get(f"/api/v1/boxes/{box_id}")
        return self._parse_box(data)

    def get_boxes_by_token_id(self, token_id: str, limit: int = 20) -> list[Box]:
        """Return boxes containing a specific token (useful for finding pool/oracle boxes)."""
        data = self._get(f"/api/v1/boxes/unspent/byTokenId/{token_id}?limit={limit}")
        return [self._parse_box(b) for b in data.get("items", [])]

    def get_boxes_by_ergo_tree(self, ergo_tree_hex: str, limit: int = 20) -> list[Box]:
        """Return boxes matching a specific ErgoTree (P2S address)."""
        data = self._get(f"/api/v1/boxes/unspent/byErgoTree/{ergo_tree_hex}?limit={limit}")
        return [self._parse_box(b) for b in data.get("items", [])]

    # ------------------------------------------------------------------
    # Transactions
    # ------------------------------------------------------------------

    def get_transaction(self, tx_id: str) -> Transaction:
        """
        Return a transaction which is in a block, with its block, height and confirmations.

        A transaction which waits or does not exist raises ErgoNodeError with status_code 404.
        """
        tx = self._parse_transaction(self._get(f"/api/v1/transactions/{tx_id}"))
        if tx.tx_id and tx.tx_id != tx_id:
            raise ErgoNodeError(f"Transaction ID mismatch: expected {tx_id}, got {tx.tx_id}")
        return tx

    def get_mempool_transactions(self, address: str) -> list[dict[str, Any]]:
        """Return pending (unconfirmed) transactions for an address."""
        data = self._get(f"/api/v1/mempool/transactions/byAddress/{address}")
        if not isinstance(data, dict):
            raise ErgoNodeError("Unexpected mempool transactions response from Explorer.")
        items = data.get("items", [])
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise ErgoNodeError("Unexpected mempool transactions items from Explorer.")
        return items

    def get_transaction_history(
        self, address: str, offset: int = 0, limit: int = 20
    ) -> list[Transaction]:
        """
        Get recent transaction history for an address.

        Args:
            address: Ergo address
            offset: pagination offset
            limit: max transactions to return (default 20)

        Returns:
            list[Transaction]: recent transactions, newest first
        """
        data = self._get(
            f"/api/v1/addresses/{address}/transactions?offset={offset}&limit={limit}"
        )
        return [self._parse_transaction(tx) for tx in data.get("items", [])]

    def submit_transaction(self, signed_tx: dict[str, Any]) -> str:
        """
        Submit a signed transaction to the network.

        Args:
            signed_tx: signed transaction as a dict (ErgoTransaction format)

        Returns:
            str: transaction ID

        Raises:
            SubmissionUnknown: no clear answer, the transaction may be on its way
            ErgoNodeError: the transaction was refused or could not be sent
        """
        raw_id = signed_tx.get("id")
        tx_id = raw_id if isinstance(raw_id, str) and raw_id else str(raw_id)
        own_node = self._is_own_node()
        url = (
            f"{self.node_url}/transactions" if own_node
            else f"{self.explorer_url}/api/v1/mempool/transactions/submit"
        )
        try:
            response = self._client.post(url, json=signed_tx, headers=self._node_headers() if own_node else {})
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
            raise ErgoNodeError(f"Transaction not sent, no connection to {url}: {e}") from e
        except httpx.HTTPError as e:
            raise SubmissionUnknown(tx_id, type(e).__name__) from e
        if response.status_code >= 500 or response.status_code == 408:
            raise SubmissionUnknown(tx_id, f"status {response.status_code}")
        if response.status_code != 200:
            raise ErgoNodeError(
                f"Transaction rejected: {response.status_code} — {response.text}", response.status_code
            )
        try:
            result = response.json()
        except ValueError as e:
            raise SubmissionUnknown(tx_id, "unreadable answer") from e
        returned = result.get("id") if isinstance(result, dict) else result
        if not _is_tx_id(returned) or (isinstance(raw_id, str) and raw_id and returned.lower() != raw_id.lower()):
            raise SubmissionUnknown(tx_id, "unexpected answer")
        return returned

    # ------------------------------------------------------------------
    # Script compilation
    # ------------------------------------------------------------------

    def compile_script(
        self,
        source: str,
        compile_node_url: str = "https://node.ergo.watch",
    ) -> dict[str, str]:
        """
        Compile ErgoScript source code into a P2S address.

        This calls the Ergo node's /script/p2sAddress endpoint.
        By default, uses the public node.ergo.watch since the Explorer API
        doesn't expose script compilation.

        Args:
            source: ErgoScript source code
            compile_node_url: URL of an Ergo node that exposes /script/ endpoints.
                              Default: node.ergo.watch (public full node)

        Returns:
            dict with keys:
                - 'address': the P2S address (base58)

        Raises:
            ErgoNodeError: if compilation fails (syntax error, type error, etc.)
        """
        url = f"{compile_node_url.rstrip('/')}/script/p2sAddress"
        response = self._client.post(url, json={"source": source})
        if response.status_code != 200:
            error_detail = response.json().get("detail", response.text)
            raise ErgoNodeError(f"Script compilation failed: {error_detail}")
        return response.json()

    # ------------------------------------------------------------------
    # Oracle
    # ------------------------------------------------------------------

    def get_oracle_pool_box(self, oracle_pool_nft_id: str) -> Box:
        """
        Fetch the live oracle pool box by its NFT ID.
        Used to read ERG/USD price and other data feeds.

        The price is stored in register R4 as nanoERG per 1 USD cent.
        """
        boxes = self.get_boxes_by_token_id(oracle_pool_nft_id, limit=1)
        if not boxes:
            raise ErgoNodeError(f"Oracle pool box not found for NFT: {oracle_pool_nft_id}")
        return boxes[0]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get(self, path: str) -> Any:
        explorer_path = path.startswith("/api/v1")
        url = f"{self.explorer_url if explorer_path else self.node_url}{path}"
        response = self._client.get(url, headers={} if explorer_path else self._node_headers())
        if response.status_code != 200:
            raise ErgoNodeError(
                f"API error {response.status_code} for {url}: {response.text}", response.status_code
            )
        try:
            return response.json()
        except ValueError as e:
            raise ErgoNodeError(
                f"Unreadable JSON response from {url}: {response.text}", response.status_code
            ) from e

    def _parse_transaction(self, data: Any) -> Transaction:
        if not isinstance(data, dict):
            raise ErgoNodeError("Unexpected transaction response from Explorer.")
        raw_id = data.get("id")
        tx_id = raw_id if isinstance(raw_id, str) else ""
        raw_block_id = data.get("blockId")
        block_id = raw_block_id if isinstance(raw_block_id, str) and raw_block_id else None
        raw_height = data.get("inclusionHeight")
        inclusion_height = raw_height if type(raw_height) is int and raw_height >= 0 else None
        raw_confs = data.get("numConfirmations")
        confirmations = raw_confs if type(raw_confs) is int and raw_confs >= 0 else 0
        inputs = data["inputs"] if isinstance(data.get("inputs"), list) else []
        outputs = data["outputs"] if isinstance(data.get("outputs"), list) else []
        confirmed = bool(block_id and inclusion_height is not None and confirmations > 0)
        return Transaction(
            tx_id=tx_id,
            inputs=inputs,
            outputs=outputs,
            confirmed=confirmed,
            confirmations=confirmations,
            block_id=block_id,
            inclusion_height=inclusion_height,
        )

    def _parse_box(self, data: dict[str, Any]) -> Box:
        tokens = [
            Token(
                token_id=t["tokenId"],
                amount=int(t["amount"]),
                name=t.get("name"),
                decimals=int(t.get("decimals") or 0),
            )
            for t in data.get("assets", [])
        ]
        return Box(
            box_id=data["boxId"],
            value=int(data["value"]),
            ergo_tree=data["ergoTree"],
            address=data.get("address"),
            creation_height=int(data.get("creationHeight", 0)),
            index=int(data.get("index", 0)),
            transaction_id=data.get("transactionId"),
            tokens=tokens,
            additional_registers=data.get("additionalRegisters", {}),
        )

    def close(self) -> None:
        """Close the underlying HTTP client."""
        self._client.close()

    def __enter__(self) -> ErgoNode:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
