"""The toolkit's read-only DEX calls use its configured Spectrum adapter."""

from unittest.mock import MagicMock

from ergo_agent.core.models import SwapQuote
from ergo_agent.tools.toolkit import ErgoToolkit


def test_quote_and_oracle_fallback_use_spectrum_adapter():
    node = MagicMock()
    toolkit = ErgoToolkit(node, MagicMock())
    toolkit._spectrum.get_quote = MagicMock(return_value=SwapQuote(
        pool_id="pool", token_in_id="00" * 32, token_in_amount=1_000_000_000,
        token_out_id="ab" * 32, token_out_amount=30,
        price_impact_pct=0.0, fee_pct=0.3,
    ))
    quote = toolkit.get_swap_quote("ERG", "SigUSD", amount_erg=1.0)
    assert quote["token_out_amount"] == 30
    toolkit._spectrum.get_quote.assert_called_once()

    toolkit._oracle.get_erg_usd_price = MagicMock(side_effect=RuntimeError("oracle unavailable"))
    toolkit._spectrum.get_erg_price_in_sigusd = MagicMock(return_value=0.31)
    price = toolkit.get_erg_price()
    assert price["erg_usd"] == 0.31
    assert price["source"] == "Spectrum DEX spot price"
    toolkit._spectrum.get_erg_price_in_sigusd.assert_called_once()
    node.submit_transaction.assert_not_called()
