"""Local HTTP servers exercise Explorer reads and private-node submissions."""

import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from ergo_agent.core.node import ErgoNode
from ergo_agent.core.wallet import Wallet

ADDRESS = "9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By"


@contextmanager
def local_server():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def respond(self, data):
            payload = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            calls.append(("GET", self.path, self.headers.get("api_key")))
            if self.path.endswith("/networkState"):
                self.respond({"height": 120})
            elif self.path.endswith("/balance/total"):
                self.respond({"confirmed": {"nanoErgs": 0, "tokens": []}})
            else:
                self.respond({"items": []})

        def do_POST(self):
            calls.append(("POST", self.path, self.headers.get("api_key")))
            length = int(self.headers.get("Content-Length", "0"))
            self.rfile.read(length)
            if self.path.endswith("/wallet/transaction/sign"):
                self.respond({"id": "signed"})
            elif self.path.endswith("/api/v1/mempool/transactions/submit"):
                self.respond({"id": "tx-id"})
            else:
                self.respond("tx-id")

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_plain_node_uses_explorer_for_reads_and_own_node_for_signing():
    with local_server() as (node_url, node_calls), local_server() as (explorer_url, explorer_calls):
        node = ErgoNode(node_url=node_url, explorer_url=explorer_url, api_key="test-key")
        assert node.get_height() == 120
        assert node.get_balance(ADDRESS).erg == 0
        assert node.get_unspent_boxes(ADDRESS) == []
        assert node.submit_transaction({"id": "signed"}) == "tx-id"
        assert Wallet.from_node_wallet(ADDRESS).sign_transaction({"inputs": []}, node) == {
            "id": "signed"
        }
        node.close()

    assert [path for _, path, _ in node_calls] == [
        "/transactions", "/wallet/transaction/sign"
    ]
    assert all(key == "test-key" for _, _, key in node_calls)
    assert len(explorer_calls) == 3
    assert all(key is None for _, _, key in explorer_calls)
    assert any(ADDRESS in path for _, path, _ in explorer_calls)


def test_public_node_spelling_routes_submission_to_explorer_without_key():
    with local_server() as (explorer_url, calls):
        node = ErgoNode(
            node_url="https://API.ERGOPLATFORM.COM:443",
            explorer_url=explorer_url,
            api_key="test-key",
        )
        assert node.get_height() == 120
        assert node.submit_transaction({"id": "signed"}) == "tx-id"
        node.close()

    assert [path for _, path, _ in calls] == [
        "/api/v1/networkState", "/api/v1/mempool/transactions/submit"
    ]
    assert all(key is None for _, _, key in calls)
