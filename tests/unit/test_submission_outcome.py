"""A lost answer must not hide a payment from the limits, or make an agent pay twice."""

import json
import socket
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import MagicMock

import pytest

from ergo_agent.core.node import ErgoNode, ErgoNodeError, SubmissionUnknown
from ergo_agent.tools import ErgoToolkit, SafetyConfig, SafetyViolation

ADDRESS = "9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By"
TX_ID = "ab" * 32


@contextmanager
def node_which(answer):
    """A local node whose answer to POST /transactions is the given function."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            answer(self)

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    node = ErgoNode(node_url=f"http://127.0.0.1:{server.server_port}", api_key="key", timeout=0.4)
    try:
        yield node
    finally:
        node.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def send(status, body):
    def answer(handler):
        handler.send_response(status)
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
    return answer


def hang_up(handler):
    handler.connection.shutdown(socket.SHUT_RDWR)
    handler.close_connection = True


def too_slow(handler):
    time.sleep(0.8)


@pytest.fixture
def toolkit_for(monkeypatch):
    """A toolkit whose transactions are built and signed without a wallet."""
    monkeypatch.setattr(
        "ergo_agent.core.builder.TransactionBuilder.build",
        lambda self: {"inputs": [{"boxId": "cd" * 32}]},
    )

    def make(node):
        wallet = MagicMock(address=ADDRESS, read_only=False)
        wallet.sign_transaction.return_value = {"id": TX_ID}
        return ErgoToolkit(node, wallet, SafetyConfig(max_erg_per_tx=2.0, max_erg_per_day=3.0))
    return make


NO_CLEAR_ANSWER = {
    "connection closed": hang_up,
    "timeout": too_slow,
    "server error": send(500, b'{"error": 500}'),
    "request timeout": send(408, b""),
    "unreadable answer": send(200, b"<html>"),
}


@pytest.mark.parametrize("name", NO_CLEAR_ANSWER)
def test_payment_without_a_clear_answer_counts_and_names_the_transaction(toolkit_for, name):
    with node_which(NO_CLEAR_ANSWER[name]) as node:
        toolkit = toolkit_for(node)
        with pytest.raises(SubmissionUnknown) as error:
            toolkit.send_funds(ADDRESS, 2.0)
        assert error.value.tx_id == TX_ID
        assert TX_ID in str(error.value)
        assert toolkit.get_safety_status()["daily_erg_spent"] == 2.0
        assert toolkit.get_safety_status()["actions_last_hour"] == 1
        with pytest.raises(SafetyViolation, match="daily limit"):
            toolkit.send_funds(ADDRESS, 2.0)


def test_agent_reads_that_the_payment_may_be_on_its_way(toolkit_for):
    with node_which(hang_up) as node:
        result = json.loads(toolkit_for(node).execute_tool("send_funds", {"to": ADDRESS, "amount_erg": 1.0}))
    assert result["error"] == "submission_unknown"
    assert result["tx_id"] == TX_ID
    assert "before you pay again" in result["message"]


def test_refused_payment_does_not_count(toolkit_for):
    with node_which(send(400, b'{"error": 400, "reason": "bad.request"}')) as node:
        toolkit = toolkit_for(node)
        with pytest.raises(ErgoNodeError, match="rejected: 400") as error:
            toolkit.send_funds(ADDRESS, 2.0)
        assert not isinstance(error.value, SubmissionUnknown)
        assert toolkit.get_safety_status()["daily_erg_spent"] == 0
        assert toolkit.get_safety_status()["actions_last_hour"] == 0


def test_payment_without_a_connection_does_not_count(toolkit_for):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    toolkit = toolkit_for(ErgoNode(node_url=f"http://127.0.0.1:{port}", timeout=2.0))
    with pytest.raises(ErgoNodeError, match="not sent") as error:
        toolkit.send_funds(ADDRESS, 2.0)
    assert not isinstance(error.value, SubmissionUnknown)
    assert toolkit.get_safety_status()["daily_erg_spent"] == 0


def test_a_payment_which_another_one_overtakes_is_checked_again(toolkit_for):
    asked = []
    with node_which(lambda handler: (asked.append(1), send(200, json.dumps(TX_ID).encode())(handler))) as node:
        toolkit = toolkit_for(node)

        def sign(*_):
            toolkit._wallet.sign_transaction.side_effect = None
            toolkit.send_funds(ADDRESS, 2.0)
            return {"id": TX_ID}

        toolkit._wallet.sign_transaction.side_effect = sign
        with pytest.raises(SafetyViolation, match="daily limit"):
            toolkit.send_funds(ADDRESS, 2.0)
    assert asked == [1]
    assert toolkit.get_safety_status()["daily_erg_spent"] == 2.0


def test_accepted_payment_and_mint_count_once(toolkit_for):
    with node_which(send(200, json.dumps(TX_ID).encode())) as node:
        toolkit = toolkit_for(node)
        assert toolkit.send_funds(ADDRESS, 1.0)["tx_id"] == TX_ID
        assert toolkit.get_safety_status()["daily_erg_spent"] == 1.0
        assert toolkit.get_safety_status()["actions_last_hour"] == 1


def test_mint_without_a_clear_answer_counts(toolkit_for):
    with node_which(hang_up) as node:
        toolkit = toolkit_for(node)
        with pytest.raises(SubmissionUnknown):
            toolkit._safety.allowed_contracts = [ADDRESS]
            toolkit.mint_token("a", "b", 1, 0)
        assert toolkit.get_safety_status()["actions_last_hour"] == 1
        assert toolkit.get_safety_status()["daily_erg_spent"] > 0
