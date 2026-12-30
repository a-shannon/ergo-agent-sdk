"""The unreleased pool prototype must not be reachable through the SDK."""

import importlib.util
from unittest.mock import MagicMock

from ergo_agent.tools.toolkit import ErgoToolkit


def test_experimental_module_and_tools_are_absent():
    assert importlib.util.find_spec("ergo_agent.core.privacy") is None
    assert importlib.util.find_spec("ergo_agent.defi.cash_v3") is None

    node = MagicMock()
    toolkit = ErgoToolkit(node, MagicMock())
    removed = {"get_cash_pools", "deposit_cash_to_pool", "withdraw_cash_privately"}
    assert all(not hasattr(toolkit, name) for name in removed)
    assert not removed & {tool["function"]["name"] for tool in toolkit.to_openai_tools()}
    assert not removed & {tool["name"] for tool in toolkit.to_anthropic_tools()}
    for name in removed:
        assert "Unknown tool" in toolkit.execute_tool(name, {})
    node.submit_transaction.assert_not_called()
