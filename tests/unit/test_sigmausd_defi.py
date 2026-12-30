"""SigmaUSD transaction builders are disabled until a real bank flow exists."""

from unittest.mock import MagicMock

import pytest

from ergo_agent.defi.sigmausd import SigmaUSD


@pytest.mark.parametrize(
    "method",
    [
        "build_mint_sigusd_tx",
        "build_mint_sigrsv_tx",
        "build_redeem_sigusd_tx",
        "build_redeem_sigrsv_tx",
    ],
)
def test_transaction_builder_unavailable(method):
    node = MagicMock()
    client = SigmaUSD(node)
    with pytest.raises(RuntimeError, match="unavailable.*spendable by anyone"):
        getattr(client, method)(100, MagicMock())
    node.get_unspent_boxes.assert_not_called()
