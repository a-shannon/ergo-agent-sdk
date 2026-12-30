"""Receiver allowlist rules for wallet, contract, and protocol destinations."""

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
