"""Preview a native token mint. Live submission requires an explicit switch."""

import os

from ergo_agent import ErgoNode, Wallet
from ergo_agent.tools import ErgoToolkit, SafetyConfig


def main() -> None:
    node_url = os.getenv("ERGO_NODE_URL")
    wallet_address = os.getenv("ERGO_WALLET_ADDRESS")
    api_key = os.getenv("ERGO_NODE_API_KEY")
    if not node_url or not wallet_address:
        raise SystemExit("Set ERGO_NODE_URL and ERGO_WALLET_ADDRESS before running this example.")

    node = ErgoNode(node_url=node_url, api_key=api_key)
    wallet = Wallet.from_node_wallet(wallet_address)
    safety = SafetyConfig(allowed_contracts=[wallet.address], dry_run=True)
    toolkit = ErgoToolkit(node=node, wallet=wallet, safety=safety)

    preview = toolkit.mint_token(
        name="AgentCoin",
        description="Example native token",
        amount=1_000_000,
        decimals=4,
    )
    print("Preview:", preview)

    if os.getenv("ERGO_LIVE_MINT") != "1":
        print("Live mint skipped. Set ERGO_LIVE_MINT=1 to submit intentionally.")
        return
    if not api_key:
        raise SystemExit("Set ERGO_NODE_API_KEY before enabling a live mint.")

    safety.dry_run = False
    result = toolkit.mint_token(
        name="AgentCoin",
        description="Example native token",
        amount=1_000_000,
        decimals=4,
    )
    print("Submitted:", result)


if __name__ == "__main__":
    main()
