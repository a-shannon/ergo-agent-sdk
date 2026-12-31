"""Every model gets the same tools, and the tools can be called the way each model calls them."""

import inspect
import json
from unittest.mock import MagicMock

import pytest

from ergo_agent.tools import ErgoToolkit, SafetyConfig

ADDRESS = "3WwRq8EdkgiBsG2EFeGXpNaYbCXgQJ8PWxpiZC2qj4Yzokiv5Y5J"


@pytest.fixture
def toolkit():
    return ErgoToolkit(MagicMock(), MagicMock(address=ADDRESS), SafetyConfig(dry_run=True))


def test_openai_and_anthropic_get_the_same_tools(toolkit):
    anthropic = {t["name"]: (t["description"], t["input_schema"]) for t in toolkit.to_anthropic_tools()}
    openai = {t["function"]["name"]: (t["function"]["description"], t["function"]["parameters"])
              for t in toolkit.to_openai_tools()}
    assert openai == anthropic
    assert len(anthropic) == 10


def test_langchain_gets_the_same_tools(toolkit):
    pytest.importorskip("langchain_core")
    names = [t.name for t in toolkit.to_langchain_tools()]
    assert sorted(names) == sorted(t["name"] for t in toolkit.to_anthropic_tools())


def test_every_tool_has_a_method_with_the_same_arguments(toolkit):
    for tool in toolkit.to_anthropic_tools():
        method = inspect.signature(getattr(toolkit, tool["name"]))
        assert set(tool["input_schema"]["properties"]) == set(method.parameters), tool["name"]
        needed = {n for n, p in method.parameters.items() if p.default is inspect.Parameter.empty}
        assert set(tool["input_schema"]["required"]) == needed, tool["name"]
        assert "Unknown tool" not in toolkit.execute_tool(tool["name"], {})


def test_no_tool_says_that_every_address_starts_with_9(toolkit):
    assert "starts with '9'" not in json.dumps(toolkit.to_openai_tools())


@pytest.mark.parametrize("form", [dict, json.dumps])
def test_arguments_can_be_a_dict_or_the_json_text_of_the_model(toolkit, form):
    arguments = form({"to": ADDRESS, "amount_erg": 1.5})
    assert json.loads(toolkit.execute_tool("send_funds", arguments))["would_send_erg"] == 1.5


@pytest.mark.parametrize("arguments", [{}, "", "{}", None])
def test_a_tool_without_arguments_accepts_every_empty_form(toolkit, arguments):
    assert json.loads(toolkit.execute_tool("get_safety_status", arguments))["dry_run"] is True


@pytest.mark.parametrize("arguments", ["{", "[1]", "1"])
def test_unreadable_arguments_give_an_error_and_no_payment(toolkit, arguments):
    assert "error" in json.loads(toolkit.execute_tool("send_funds", arguments))
