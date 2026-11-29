from __future__ import annotations

import base64

import pytest

from app.security.token_cipher import TokenCipher, TokenCipherError

from .fakes import KEY_B64


def test_round_trip() -> None:
    cipher = TokenCipher(KEY_B64)
    blob = cipher.encrypt("1//refresh-token", "conn-1")
    assert b"refresh" not in blob
    assert cipher.decrypt(blob, "conn-1") == "1//refresh-token"


def test_nonce_makes_ciphertexts_differ() -> None:
    cipher = TokenCipher(KEY_B64)
    assert cipher.encrypt("same", "a") != cipher.encrypt("same", "a")


def test_ciphertext_is_bound_to_its_row() -> None:
    cipher = TokenCipher(KEY_B64)
    blob = cipher.encrypt("secret", "conn-1")
    with pytest.raises(TokenCipherError):
        cipher.decrypt(blob, "conn-2")


def test_tampering_is_detected() -> None:
    cipher = TokenCipher(KEY_B64)
    blob = bytearray(cipher.encrypt("secret", "conn-1"))
    blob[-1] ^= 1
    with pytest.raises(TokenCipherError):
        cipher.decrypt(bytes(blob), "conn-1")


def test_wrong_key_fails() -> None:
    blob = TokenCipher(KEY_B64).encrypt("secret", "c")
    other = TokenCipher(base64.b64encode(b"x" * 32).decode())
    with pytest.raises(TokenCipherError):
        other.decrypt(blob, "c")


@pytest.mark.parametrize("key", ["not base64!", base64.b64encode(b"short").decode()])
def test_rejects_bad_keys(key: str) -> None:
    with pytest.raises(TokenCipherError):
        TokenCipher(key)


def test_rejects_truncated_blob() -> None:
    with pytest.raises(TokenCipherError):
        TokenCipher(KEY_B64).decrypt(b"\x01abc", "c")
