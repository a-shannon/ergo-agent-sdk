"""OpenAI function-calling tool definitions for ErgoToolkit."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ergo_agent.tools.anthropic_tools import build_anthropic_tools

if TYPE_CHECKING:
    from ergo_agent.tools.toolkit import ErgoToolkit


def build_openai_tools(toolkit: ErgoToolkit) -> list[dict[str, Any]]:
    """Return the same tools as for Anthropic, in the form of OpenAI."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool["description"],
                "parameters": tool["input_schema"],
            },
        }
        for tool in build_anthropic_tools(toolkit)
    ]
