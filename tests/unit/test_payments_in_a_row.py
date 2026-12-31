"""A wallet with one box can pay several times within one block."""

from unittest.mock import MagicMock

import httpx
import pytest

from ergo_agent.core.address import address_to_ergo_tree
from ergo_agent.core.builder import TransactionBuilder, TransactionBuilderError
from ergo_agent.core.node import ErgoNode

WALLET = "3WyiE1JvoThnR19bNKhr4vZCaoATZAi2avQKSGLihy4fCzfiHcJW"
SHOP = "3WwRq8EdkgiBsG2EFeGXpNaYbCXgQJ8PWxpiZC2qj4Yzokiv5Y5J"
TREE, SHOP_TREE = address_to_ergo_tree(WALLET), address_to_ergo_tree(SHOP)


def box(box_id, erg, tree=TREE):
    return {"boxId": box_id, "value": erg * 10**9, "ergoTree": tree, "creationHeight": 1, "assets": [],
            "additionalRegisters": {}, "transactionId": "t", "index": 0}


def tx(spends, *outputs):
    return {"id": "t", "inputs": [{"boxId": spends}], "outputs": list(outputs)}


def node_with(confirmed, waiting, *, url="http://127.0.0.1:9053", status=200):
    asked = []

    def answer(request):
        asked.append(request)
        path = request.url.path
        if path.startswith("/api/v1/boxes/unspent/byAddress/"):
            return httpx.Response(200, json={"items": confirmed})
        if path == "/api/v1/networkState":
            return httpx.Response(200, json={"height": 100})
        assert (request.method, path) == ("POST", "/transactions/unconfirmed/byErgoTree")
        assert request.read() == f'"{TREE}"'.encode()
        return httpx.Response(status, json=waiting)

    node = ErgoNode(node_url=url, api_key="key")
    node._client = httpx.Client(transport=httpx.MockTransport(answer))
    return node, asked


def inputs(node, erg):
    wallet = MagicMock(address=WALLET)
    return [i["boxId"] for i in TransactionBuilder(node, wallet).send_funds(SHOP, erg).build()["inputs"]]


def test_the_change_of_a_waiting_payment_pays_the_next_one():
    node, _ = node_with([box("old", 20)], [tx("old", box("paid", 2, SHOP_TREE), box("change", 18))])
    assert inputs(node, 1) == ["change"]


def test_boxes_of_the_receiver_are_not_ours():
    node, _ = node_with([box("old", 20)], [tx("old", box("paid", 2, SHOP_TREE), box("change", 18))])
    assert [(b.box_id, b.confirmed) for b in node.get_spendable_boxes(WALLET)] == [("change", False)]


def test_a_chain_of_waiting_payments_ends_in_its_last_change():
    waiting = [tx("change", box("paid 2", 1, SHOP_TREE), box("change 2", 17)),
               tx("old", box("paid", 2, SHOP_TREE), box("change", 18))]
    node, _ = node_with([box("old", 20)], waiting)
    assert inputs(node, 1) == ["change 2"]


def test_boxes_in_blocks_come_first():
    node, _ = node_with([box("free", 5), box("old", 20)], [tx("old", box("change", 18))])
    assert inputs(node, 1) == ["free"]
    assert sorted(inputs(node, 20)) == ["change", "free"]


def test_a_box_which_is_already_in_a_block_counts_once_and_as_confirmed():
    waiting = [tx("old", box("change", 6)), tx("change", box("change 2", 5))]
    node, _ = node_with([box("change 2", 5)], waiting)
    assert [(b.box_id, b.confirmed) for b in node.get_spendable_boxes(WALLET)] == [("change 2", True)]


def test_money_from_others_counts_when_it_is_in_a_block():
    node, _ = node_with([box("old", 5)], [tx("of somebody else", box("received", 20))])
    assert inputs(node, 1) == ["old"]
    with pytest.raises(TransactionBuilderError, match="Insufficient"):
        inputs(node, 6)


def test_without_waiting_payments_nothing_changes():
    node, asked = node_with([box("old", 20)], [])
    assert inputs(node, 1) == ["old"]
    assert [r.headers.get("api_key") for r in asked if r.method == "POST"] == ["key"]


@pytest.mark.parametrize("options", [{"status": 404}, {"url": "https://api.ergoplatform.com"}])
def test_a_node_which_can_not_say_it_leaves_the_boxes_of_the_explorer(options):
    node, _ = node_with([box("old", 20)], {"error": 404}, **options)
    assert inputs(node, 1) == ["old"]
