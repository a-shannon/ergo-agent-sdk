"""An agent can prove that its payment is in a block."""

import json
from unittest.mock import MagicMock

import httpx
import pytest

from ergo_agent.core.node import ErgoNode, ErgoNodeError
from ergo_agent.tools import ErgoToolkit

ADDRESS = "9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By"
TX_ID = "ab" * 32
IN_A_BLOCK = {"id": TX_ID, "blockId": "cd" * 32, "inclusionHeight": 4261, "numConfirmations": 16,
              "inputs": [{"boxId": "1"}], "outputs": [{"boxId": "2"}]}


def node_with(*chain, mempool=()):
    """An Explorer which gives one of the `chain` answers after the other. None means 404."""
    answers = list(chain)

    def explorer(request):
        if "/mempool/transactions/byAddress/" in request.url.path:
            return httpx.Response(200, json={"items": [{"id": tx_id} for tx_id in mempool]})
        if request.url.path.endswith("/addresses/" + ADDRESS + "/transactions"):
            return httpx.Response(200, json={"items": [IN_A_BLOCK]})
        assert request.url.path == f"/api/v1/transactions/{TX_ID}"
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, int):
            return httpx.Response(answer, json={"status": answer})
        return httpx.Response(200, json=answer)

    node = ErgoNode()
    node._client = httpx.Client(transport=httpx.MockTransport(explorer))
    return node


def status(node):
    wallet = MagicMock(address=ADDRESS)
    return json.loads(ErgoToolkit(node, wallet).execute_tool("get_transaction_status", {"tx_id": TX_ID}))


def test_get_transaction_and_history_return_the_block():
    node = node_with(IN_A_BLOCK)
    for tx in (node.get_transaction(TX_ID), *node.get_transaction_history(ADDRESS)):
        assert (tx.tx_id, tx.confirmed, tx.confirmations) == (TX_ID, True, 16)
        assert (tx.block_id, tx.inclusion_height) == ("cd" * 32, 4261)
        assert (tx.inputs, tx.outputs) == ([{"boxId": "1"}], [{"boxId": "2"}])


def test_status_of_a_confirmed_payment():
    assert status(node_with(IN_A_BLOCK)) == {
        "tx_id": TX_ID, "status": "confirmed", "confirmations": 16,
        "inclusion_height": 4261, "block_id": "cd" * 32,
    }


def test_status_of_a_waiting_payment():
    assert status(node_with(404, mempool=[TX_ID])) == {"tx_id": TX_ID, "status": "pending", "confirmations": 0}


def test_payment_which_gets_into_a_block_between_the_two_questions():
    assert status(node_with(404, IN_A_BLOCK))["status"] == "confirmed"


def test_unknown_payment_is_no_reason_to_pay_again():
    result = status(node_with(404, mempool=["ef" * 32]))
    assert result["status"] == "not_found"
    assert "does not prove" in result["note"]


def test_a_broken_explorer_is_not_a_missing_payment():
    assert "API error 503" in status(node_with(503))["error"]
    with pytest.raises(ErgoNodeError) as error:
        node_with(503).get_transaction(TX_ID)
    assert error.value.status_code == 503
