"""
Ergo address utilities: validation, encoding, ErgoTree resolution.

Ergo uses a custom Base58 encoding with Blake2b-256 checksums.
Address format: network_byte + content_bytes + checksum (4 bytes)

Network types:
  - 0x01 = mainnet P2PK
  - 0x02 = mainnet P2SH
  - 0x03 = mainnet P2S
  - 0x11 = testnet P2PK
  etc.

Reference: https://docs.ergoplatform.com/dev/wallet/address/
"""

import hashlib

import ergo_lib_python.chain as ergo_chain

_BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _address_bytes(address: str) -> bytes:
    """Decode an Ergo address and verify its four-byte checksum."""
    validate_address(address)
    if not isinstance(address, str) or not address:
        raise ValueError("Address must be a nonempty string")
    value = 0
    for char in address:
        value = value * 58 + _BASE58_ALPHABET.index(char)
    leading_zeroes = len(address) - len(address.lstrip("1"))
    body = value.to_bytes((value.bit_length() + 7) // 8, "big") if value else b""
    decoded = b"\x00" * leading_zeroes + body
    if len(decoded) < 5:
        raise ValueError("Address is too short")
    checksum = hashlib.blake2b(decoded[:-4], digest_size=32).digest()[:4]
    if checksum != decoded[-4:]:
        raise ValueError("Invalid address checksum")
    return decoded


class AddressError(Exception):
    """Raised for invalid Ergo addresses."""
    pass

def validate_address(address: str) -> bool:
    """
    Validate an Ergo address using the native Sigma-Rust bindings.

    Args:
        address: Ergo address string (Base58 encoded)

    Returns:
        True if valid

    Raises:
        AddressError: if the address is malformed or has a bad checksum
    """
    try:
        ergo_chain.Address(address)
        return True
    except Exception as e:
        raise AddressError(f"Invalid Ergo Address: {e}") from None

def is_valid_address(address: str) -> bool:
    """Check if an Ergo address is valid without raising exceptions."""
    try:
        return validate_address(address)
    except AddressError:
        return False

def is_mainnet_address(address: str) -> bool:
    """Check if address is a mainnet address."""
    try:
        return _address_bytes(address)[0] >> 4 == 0
    except Exception:
        return False

def is_p2pk_address(address: str) -> bool:
    """Check if address is a P2PK (pay-to-public-key) address."""
    try:
        decoded = _address_bytes(address)
        return len(decoded) == 38 and decoded[0] in (0x01, 0x11)
    except Exception:
        return False

def get_address_type(address: str) -> str:
    """Return a human-readable address type."""
    try:
        decoded = _address_bytes(address)
        network = {0: "mainnet", 1: "testnet"}[decoded[0] >> 4]
        kind = {1: "P2PK", 2: "P2SH", 3: "P2S"}[decoded[0] & 0x0F]
        if kind == "P2PK" and len(decoded) != 38:
            return "invalid"
        return f"{network}-{kind}"
    except Exception:
        return "invalid"

def address_to_ergo_tree(address: str, node_url: str = "ignored") -> str:
    """
    Convert an Ergo address to its ErgoTree hex representation.

    Uses natively compiled `ergo_lib` rust bindings to generate the exact ErgoTree
    offline, eliminating the need to query the node API.

    Args:
        address: valid Ergo address
        node_url: Kept for backwards compatibility but ignored.

    Returns:
        str: ErgoTree hex string
    """
    try:
        addr = ergo_chain.Address(address)
        return bytes(addr.ergo_tree()).hex()
    except Exception as e:
        raise AddressError(f"Failed to generate ErgoTree from address: {e}") from None
