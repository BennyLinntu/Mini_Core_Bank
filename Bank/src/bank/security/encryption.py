"""Field encryption with AES-256-GCM for values the database should never see."""

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_VERSION = b"\x01"
_NONCE_BYTES = 12


class DecryptionFailed(Exception):
    """Wrong key, damaged data, or data copied from another record."""


class FieldCipher:
    """Stored value: version byte, random nonce, then ciphertext and tag.

    `context` ties a value to its record. Copying it to another customer makes it unreadable.
    """

    def __init__(self, key: bytes) -> None:
        self._aead = AESGCM(key)

    def encrypt(self, value: str, *, context: str) -> bytes:
        nonce = os.urandom(_NONCE_BYTES)
        return _VERSION + nonce + self._aead.encrypt(nonce, value.encode(), context.encode())

    def decrypt(self, stored: bytes, *, context: str) -> str:
        if stored[:1] != _VERSION:
            raise DecryptionFailed("unknown version")
        nonce, body = stored[1 : 1 + _NONCE_BYTES], stored[1 + _NONCE_BYTES :]
        try:
            return self._aead.decrypt(nonce, body, context.encode()).decode()
        except InvalidTag:
            raise DecryptionFailed("the value could not be authenticated") from None
