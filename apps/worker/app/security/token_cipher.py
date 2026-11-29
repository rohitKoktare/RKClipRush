"""AES-256-GCM encryption for OAuth tokens at rest.

Format: version (1 byte) || nonce (12 bytes) || ciphertext+tag.
The associated data binds each ciphertext to its row (the connection id), so a
token copied into another row fails to decrypt.

The key comes from TOKEN_ENCRYPTION_KEY (base64, 32 bytes) and never reaches
the database. Generate one with:
    python -c "import base64, os; print(base64.b64encode(os.urandom(32)).decode())"
"""

from __future__ import annotations

import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VERSION = 1
NONCE_BYTES = 12


class TokenCipherError(ValueError):
    """Bad key, or a ciphertext that is corrupt or bound to another row."""


class TokenCipher:
    def __init__(self, key_b64: str) -> None:
        try:
            key = base64.b64decode(key_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise TokenCipherError("TOKEN_ENCRYPTION_KEY must be valid base64") from exc
        if len(key) != 32:
            raise TokenCipherError("TOKEN_ENCRYPTION_KEY must decode to exactly 32 bytes")
        self._aead = AESGCM(key)

    def encrypt(self, plaintext: str, associated_data: str) -> bytes:
        nonce = os.urandom(NONCE_BYTES)
        sealed = self._aead.encrypt(nonce, plaintext.encode(), associated_data.encode())
        return bytes([VERSION]) + nonce + sealed

    def decrypt(self, blob: bytes, associated_data: str) -> str:
        if len(blob) < 1 + NONCE_BYTES + 16 or blob[0] != VERSION:
            raise TokenCipherError("unsupported or truncated token ciphertext")
        nonce, sealed = blob[1 : 1 + NONCE_BYTES], blob[1 + NONCE_BYTES :]
        try:
            return self._aead.decrypt(nonce, sealed, associated_data.encode()).decode()
        except InvalidTag as exc:
            raise TokenCipherError("token ciphertext failed authentication") from exc
