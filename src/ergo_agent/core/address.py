"""Ergo address validation, network classification and ErgoTree resolution."""

import hashlib

try:
    import ergo_lib_python.chain as ergo_chain
except ImportError:
    ergo_chain = None  # type: ignore[assignment]

_BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_FIELD_PRIME = 2**256 - 2**32 - 977


class AddressError(Exception):
    """Raised for invalid Ergo addresses."""


def _valid_p2pk_point(pubkey: bytes) -> bool:
    if len(pubkey) != 33 or pubkey[0] not in (2, 3):
        return False
    x = int.from_bytes(pubkey[1:], "big")
    if x >= _FIELD_PRIME:
        return False
    rhs = (pow(x, 3, _FIELD_PRIME) + 7) % _FIELD_PRIME
    return rhs != 0 and pow(rhs, (_FIELD_PRIME - 1) // 2, _FIELD_PRIME) == 1


def _address_bytes(address: str) -> bytes:
    """Decode Base58, verify the checksum and check the address type byte."""
    if not isinstance(address, str) or not address or len(address) > 10_000:
        raise ValueError("Address must be a nonempty Base58 string")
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
    prefix = decoded[0]
    if prefix >> 4 not in (0, 1) or prefix & 0x0F not in (1, 2, 3):
        raise ValueError("Invalid address type byte")
    if prefix & 0x0F == 2 and len(decoded) != 29:
        raise ValueError("Invalid P2SH address length")
    if prefix & 0x0F == 3 and len(decoded) < 6:
        raise ValueError("Empty P2S script")
    if prefix & 0x0F == 1 and not _valid_p2pk_point(decoded[1:-4]):
        raise ValueError("Invalid P2PK public key")
    return decoded


def validate_address(address: str) -> bool:
    """Validate the Base58 checksum, network byte and address payload."""
    try:
        _address_bytes(address)
        if ergo_chain is not None:
            ergo_chain.Address(address)
        return True
    except Exception as exc:
        raise AddressError(f"Invalid Ergo Address: {exc}") from None


def is_valid_address(address: str) -> bool:
    """Check if an Ergo address is valid without raising exceptions."""
    try:
        return validate_address(address)
    except AddressError:
        return False


def is_mainnet_address(address: str) -> bool:
    """Check if a valid address has a mainnet type byte."""
    try:
        return _address_bytes(address)[0] >> 4 == 0
    except Exception:
        return False


def is_p2pk_address(address: str) -> bool:
    """Check the type byte and exact payload length of a P2PK address."""
    try:
        decoded = _address_bytes(address)
        return len(decoded) == 38 and decoded[0] in (0x01, 0x11)
    except Exception:
        return False


def get_address_type(address: str) -> str:
    """Return the network and address kind encoded in the type byte."""
    try:
        prefix = _address_bytes(address)[0]
        network = "mainnet" if prefix >> 4 == 0 else "testnet"
        kind = {1: "P2PK", 2: "P2SH", 3: "P2S"}[prefix & 0x0F]
        return f"{network}-{kind}"
    except Exception:
        return "invalid"


def address_to_ergo_tree(address: str, node_url: str = "ignored") -> str:
    """Convert P2PK and P2S addresses offline, with a binding for P2SH."""
    try:
        decoded = _address_bytes(address)
        kind = decoded[0] & 0x0F
        payload = decoded[1:-4]
        if kind == 1:
            return (b"\x00\x08\xcd" + payload).hex()
        if kind == 3:
            return payload.hex()
        if ergo_chain is None:
            raise AddressError("P2SH conversion requires ergo-lib-python")
        return bytes(ergo_chain.Address(address).ergo_tree()).hex()
    except Exception as exc:
        raise AddressError(f"Failed to generate ErgoTree from address: {exc}") from None
