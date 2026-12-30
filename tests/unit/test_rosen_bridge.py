"""Rosen bridge construction is disabled until real lock data is available."""

from unittest.mock import MagicMock

import pytest

from ergo_agent.defi.rosen import RosenBridge


def test_bridge_builder_unavailable():
    node = MagicMock()
    with pytest.raises(RuntimeError, match="unavailable.*invalid"):
        RosenBridge(node).build_bridge_tx("Cardano", "addr1", 1.0, {}, MagicMock())
    node.get_unspent_boxes.assert_not_called()
