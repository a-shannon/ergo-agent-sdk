"""Check the README's Python calls without running network code."""

import ast
import re
import runpy
import sys
import textwrap
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest

from ergo_agent.core.address import is_valid_address

DISABLED_ACTIONS = frozenset({
    "swap_erg_for_token", "mint_sigusd", "redeem_sigusd",
    "mint_sigmrsv", "redeem_sigmrsv", "bridge_assets",
})


def test_readme_python_calls():
    readme = Path(__file__).resolve().parents[2] / "README.md"
    readme_text = readme.read_text(encoding="utf-8")
    assert 'pip install "ergo-agent-sdk==0.3.3"' in readme_text
    blocks = re.findall(r"```python\n(.*?)\n```", readme_text, re.S)
    assert len(blocks) == 5
    wallet_addresses = 0
    sends = 0
    for block in blocks:
        for node in ast.walk(ast.parse(block)):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr in {"read_only", "from_node_wallet"}:
                assert node.args and isinstance(node.args[0], ast.Constant)
                assert is_valid_address(node.args[0].value)
                wallet_addresses += 1
            if node.func.attr == "send_funds":
                receiver = next((kw.value for kw in node.keywords if kw.arg == "to"), None)
                assert isinstance(receiver, ast.Attribute)
                assert isinstance(receiver.value, ast.Name) and receiver.value.id == "wallet"
                assert receiver.attr == "address"
                sends += 1
    assert wallet_addresses == 2 and sends == 1


class NetworkNeeded(Exception):
    pass


class RecordingClient:
    def __init__(self):
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        raise NetworkNeeded(url)

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        raise NetworkNeeded(url)


def test_readme_snippets_run_until_network(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    readme = Path(__file__).resolve().parents[2] / "README.md"
    blocks = re.findall(r"```python\n(.*?)\n```", readme.read_text(encoding="utf-8"), re.S)
    assert len(blocks) == 5

    transport = RecordingClient()
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: transport)

    read_context = {}
    with pytest.raises(NetworkNeeded):
        exec(compile(blocks[0], "README.md", "exec"), read_context)
    assert transport.calls[-1][0] == "GET"
    assert transport.calls[-1][1].startswith("https://api.ergoplatform.com/")

    write_context = {}
    with pytest.raises(NetworkNeeded):
        exec(compile(blocks[1], "README.md", "exec"), write_context)
    assert write_context["toolkit"]._safety.allowed_contracts == [
        write_context["wallet"].address
    ]
    assert transport.calls[-1][0] == "GET"
    assert transport.calls[-1][1].startswith("https://api.ergoplatform.com/")

    exec(compile(blocks[2], "README.md", "exec"), write_context)
    assert write_context["openai_tools"]
    assert write_context["anthropic_tools"]

    langchain = ModuleType("langchain_core")
    langchain_tools = ModuleType("langchain_core.tools")
    langchain_tools.tool = lambda fn: fn
    monkeypatch.setitem(sys.modules, "langchain_core", langchain)
    monkeypatch.setitem(sys.modules, "langchain_core.tools", langchain_tools)
    exec(compile(blocks[3], "README.md", "exec"), write_context)
    assert write_context["langchain_tools"]

    exec(compile(blocks[4], "README.md", "exec"), write_context)
    assert "error" in write_context["result"]


def test_guides_and_examples_avoid_disabled_calls():
    root = Path(__file__).resolve().parents[2]
    for path in [root / "README.md", *sorted((root / "docs").glob("*.md"))]:
        for block in re.findall(
            r"(?m)^[ \t]*```python[ \t]*\n(.*?)\n[ \t]*```[ \t]*$",
            path.read_text(encoding="utf-8"),
            re.S | re.M,
        ):
            tree = ast.parse(textwrap.dedent(block))
            calls = {
                node.func.attr
                for node in ast.walk(tree)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            }
            assert not calls & DISABLED_ACTIONS, path

    for path in sorted((root / "examples").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        calls = {
            node.func.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        }
        assert not calls & DISABLED_ACTIONS, path


def test_mint_example_requires_opt_in_and_key(monkeypatch):
    root = Path(__file__).resolve().parents[2]
    example = root / "examples" / "14_mint_token.py"
    if not example.exists():
        pytest.skip("Examples are not included in the source archive")
    main = runpy.run_path(str(example))["main"]
    wallet_address = "9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By"
    safety = SimpleNamespace(dry_run=True)
    toolkit = MagicMock()
    toolkit.mint_token.return_value = {"status": "dry_run"}
    node_factory = MagicMock()
    main.__globals__["ErgoNode"] = node_factory
    main.__globals__["Wallet"] = SimpleNamespace(
        from_node_wallet=lambda address: SimpleNamespace(address=address)
    )
    main.__globals__["SafetyConfig"] = MagicMock(return_value=safety)
    main.__globals__["ErgoToolkit"] = MagicMock(return_value=toolkit)
    monkeypatch.setenv("ERGO_NODE_URL", "http://example.invalid:9053")
    monkeypatch.setenv("ERGO_WALLET_ADDRESS", wallet_address)
    monkeypatch.delenv("ERGO_NODE_API_KEY", raising=False)
    monkeypatch.delenv("ERGO_LIVE_MINT", raising=False)

    main()
    assert toolkit.mint_token.call_count == 1
    assert safety.dry_run is True

    monkeypatch.setenv("ERGO_LIVE_MINT", "1")
    with pytest.raises(SystemExit, match="ERGO_NODE_API_KEY"):
        main()
    assert toolkit.mint_token.call_count == 2
    assert safety.dry_run is True

    monkeypatch.setenv("ERGO_NODE_API_KEY", "test-key")
    main()
    assert toolkit.mint_token.call_count == 4
    assert safety.dry_run is False
    assert node_factory.call_args.kwargs["api_key"] == "test-key"
