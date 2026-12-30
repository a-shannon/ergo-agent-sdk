"""Receiver allowlist rules for wallet, contract, and protocol destinations."""

import hashlib
from unittest.mock import MagicMock

import pytest

from ergo_agent.tools.safety import SafetyConfig, SafetyViolation

MAINNET_P2PK = "9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By"
OTHER_P2PK = "9hRRQKSLZguckEaYXeAaSGJ5s5YySQNxH7LSy2R7R1J5Bqdx15C"
TESTNET_P2PK = "3Wywat3mESLP1q5MLZa9ybB3z8yv3KSK27jmdg9gyYjjRk4PKKvy"
MAINNET_P2S = "fANwcV9KKuauNCwfsM1m33Vrqa8Ni2JiuBdyZJ5LJCqBLeXCcd45F2X"
MAINNET_P2SH = "7PSxKq94ynbCvfpQZLQo4a8Dc5EEPAgmdsFR4Uj"
TESTNET_P2S = "5AgXz2NXdiESoj2LjXeJdUiTqQRBdRmAvbL2YG6VQTtC7Szn9r9REHSU"
TESTNET_P2SH = "qWtzD1kcxSaDdD8nfFZZ5t1QqXQTYcfBXgTvAAF"
P2S_WITH_P2PK_TREE = "3uSPr3dDhtT6e8biJZDLMN22NyPDYp4mDwKxCdYN8AwDedicJFtHjwRW8"


@pytest.mark.parametrize("address", [MAINNET_P2PK, TESTNET_P2PK])
def test_protocol_only_list_keeps_wallet_sends(address):
    config = SafetyConfig(allowed_contracts=["privacy_pool"])
    config.validate_send(1.0, address)
    with pytest.raises(SafetyViolation, match="not in the allowed"):
        config.validate_send(1.0, "9invalid_address")


@pytest.mark.parametrize("destination", [OTHER_P2PK, TESTNET_P2PK, "x" + MAINNET_P2PK])
def test_listed_address_blocks_other_destinations(destination):
    with pytest.raises(SafetyViolation, match="not in the allowed"):
        SafetyConfig(allowed_contracts=[MAINNET_P2PK]).validate_send(1.0, destination)


@pytest.mark.parametrize("address", [MAINNET_P2PK, TESTNET_P2PK])
def test_listed_address_is_exact_and_case_sensitive(address):
    config = SafetyConfig(allowed_contracts=[address])
    config.validate_send(1.0, address)
    with pytest.raises(SafetyViolation, match="not in the allowed"):
        config.validate_send(1.0, address.swapcase())


@pytest.mark.parametrize("address", [MAINNET_P2S, MAINNET_P2SH, TESTNET_P2S, TESTNET_P2SH])
def test_contract_addresses_need_exact_listing(address):
    with pytest.raises(SafetyViolation, match="not in the allowed"):
        SafetyConfig().validate_send(1.0, address)
    config = SafetyConfig(allowed_contracts=[address])
    config.validate_send(1.0, address)
    with pytest.raises(SafetyViolation, match="not in the allowed"):
        config.validate_send(1.0, OTHER_P2PK)


def test_protocol_name_matches_exactly_and_keeps_known_callers():
    config = SafetyConfig()
    config.validate_send(1.0, "privacy_pool")
    for destination in ("spectrum", "Rosen Bridge", "SigmaUSD Bank", "prefixprivacy_poolSuffix"):
        with pytest.raises(SafetyViolation, match="not in the allowed"):
            config.validate_send(1.0, destination)


def test_names_of_unavailable_protocols_still_allow_wallets():
    config = SafetyConfig(allowed_contracts=["spectrum", "SigmaUSD", "rosen"])
    config.validate_send(1.0, MAINNET_P2PK)
    for destination in (MAINNET_P2S, "privacy_pool"):
        with pytest.raises(SafetyViolation, match="not in the allowed"):
            config.validate_send(1.0, destination)


def test_custom_pool_identifier_needs_exact_listing():
    config = SafetyConfig(allowed_contracts=["mock_pool_box_id_12345"])
    config.validate_send(1.0, "mock_pool_box_id_12345")
    with pytest.raises(SafetyViolation, match="not in the allowed"):
        config.validate_send(1.0, OTHER_P2PK)


def test_empty_list_keeps_unrestricted_destination_behavior():
    config = SafetyConfig(allowed_contracts=[])
    for destination in (MAINNET_P2PK, TESTNET_P2PK, MAINNET_P2S, MAINNET_P2SH, "other"):
        config.validate_send(1.0, destination)
    config.allowed_contracts.append(MAINNET_P2PK)
    with pytest.raises(SafetyViolation, match="not in the allowed"):
        config.validate_send(1.0, OTHER_P2PK)


def test_mint_requires_wallet_address_in_explicit_receiver_list():
    from ergo_agent.tools.toolkit import ErgoToolkit

    wallet = MagicMock()
    wallet.address = MAINNET_P2PK
    restricted = ErgoToolkit(
        MagicMock(), wallet, SafetyConfig(allowed_contracts=[OTHER_P2PK], dry_run=True)
    )
    with pytest.raises(SafetyViolation, match="not in the allowed"):
        restricted.mint_token("Example", "Test", 1, 0)

    permitted = ErgoToolkit(
        MagicMock(), wallet, SafetyConfig(allowed_contracts=[MAINNET_P2PK], dry_run=True)
    )
    assert permitted.mint_token("Example", "Test", 1, 0)["status"] == "dry_run"


def test_default_allowlist_omits_disabled_protocols():
    config = SafetyConfig()
    assert config.allowed_contracts == ["privacy_pool"]
    assert not {"sigmausd", "rosen", "spectrum"} & set(config.allowed_contracts)


def test_none_and_nonstring_receivers_fail_at_init_and_after_mutation():
    for entries in (None, [None], [1], "privacy_pool"):
        with pytest.raises(SafetyViolation, match="allowed_contracts"):
            SafetyConfig(allowed_contracts=entries)

    config = SafetyConfig()
    config.allowed_contracts = None
    with pytest.raises(SafetyViolation, match="allowed_contracts"):
        config.validate_send(1.0, MAINNET_P2PK)


def test_mainnet_p2s_with_p2pk_script_needs_exact_listing():
    from ergo_agent.core.address import get_address_type, is_p2pk_address

    assert get_address_type(P2S_WITH_P2PK_TREE) == "mainnet-P2S"
    assert not is_p2pk_address(P2S_WITH_P2PK_TREE)
    with pytest.raises(SafetyViolation, match="not in the allowed"):
        SafetyConfig().validate_send(1.0, P2S_WITH_P2PK_TREE)
    SafetyConfig(allowed_contracts=[P2S_WITH_P2PK_TREE]).validate_send(
        1.0, P2S_WITH_P2PK_TREE
    )


@pytest.mark.parametrize(
    "wallet_address,receiver",
    [(MAINNET_P2PK, TESTNET_P2PK), (TESTNET_P2PK, MAINNET_P2PK)],
)
def test_wallet_and_receiver_networks_must_match(wallet_address, receiver):
    from ergo_agent.core.builder import TransactionBuilder, TransactionBuilderError
    from ergo_agent.tools.toolkit import ErgoToolkit

    wallet = MagicMock()
    wallet.address = wallet_address
    toolkit = ErgoToolkit(MagicMock(), wallet, SafetyConfig(dry_run=True))
    with pytest.raises(SafetyViolation, match="different networks"):
        toolkit.send_funds(receiver, 1.0)
    with pytest.raises(TransactionBuilderError, match="different networks"):
        TransactionBuilder(MagicMock(), wallet).send_funds(receiver, 1.0)


def test_clean_install_address_fallback_without_native_binding(monkeypatch):
    import ergo_agent.core.address as addresses
    from ergo_agent.core.wallet import Wallet

    expected_tree = addresses.address_to_ergo_tree(MAINNET_P2PK)
    expected_script = addresses.address_to_ergo_tree(MAINNET_P2S)
    monkeypatch.setattr(addresses, "ergo_chain", None)
    assert addresses.is_valid_address(MAINNET_P2PK)
    assert addresses.is_p2pk_address(MAINNET_P2PK)
    assert addresses.is_mainnet_address(MAINNET_P2PK)
    assert addresses.address_to_ergo_tree(MAINNET_P2PK) == expected_tree
    assert addresses.address_to_ergo_tree(MAINNET_P2S) == expected_script
    assert Wallet.read_only(MAINNET_P2PK).address == MAINNET_P2PK
    assert Wallet.from_node_wallet(MAINNET_P2PK).address == MAINNET_P2PK
    SafetyConfig().validate_send(1.0, MAINNET_P2PK)


def test_fallback_rejects_empty_script_and_short_script_hash(monkeypatch):
    import ergo_agent.core.address as addresses

    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

    def encode(prefix, payload):
        raw = bytes([prefix]) + payload
        raw += hashlib.blake2b(raw, digest_size=32).digest()[:4]
        number = int.from_bytes(raw, "big")
        chars = []
        while number:
            number, index = divmod(number, 58)
            chars.append(alphabet[index])
        return "".join(reversed(chars))

    monkeypatch.setattr(addresses, "ergo_chain", None)
    assert addresses.is_valid_address(MAINNET_P2SH)
    assert not addresses.is_valid_address(encode(0x02, b"ab"))
    assert not addresses.is_valid_address(encode(0x03, b""))
