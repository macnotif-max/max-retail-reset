"""Primitives cryptographiques du protocole FUS de Samsung.

- Le serveur envoie un « nonce » chiffré ; on le déchiffre et on signe nos requêtes avec.
- Les firmwares sont livrés chiffrés (.enc4, ou .enc2 pour les très anciens) en AES-ECB.
"""

from __future__ import annotations

import base64
import hashlib
from typing import BinaryIO, Callable, Optional

from Crypto.Cipher import AES

# Clés publiques et connues du protocole (utilisées par Smart Switch / Kies).
KEY_1 = "vicopx7dqu06emacgpnpy8j8zwhduwlh"
KEY_2 = "9u7qab84rpc16gvk"

BLOCK = 16


def pkcs7_pad(data: bytes) -> bytes:
    n = BLOCK - (len(data) % BLOCK)
    return data + bytes([n]) * n


def pkcs7_unpad(data: bytes) -> bytes:
    if not data:
        raise ValueError("Données vides : impossible de retirer le remplissage.")
    n = data[-1]
    if n < 1 or n > BLOCK or data[-n:] != bytes([n]) * n:
        raise ValueError("Remplissage invalide : la clé de déchiffrement est probablement mauvaise.")
    return data[:-n]


def _aes_cbc_encrypt(data: bytes, key: bytes) -> bytes:
    return AES.new(key, AES.MODE_CBC, key[:16]).encrypt(pkcs7_pad(data))


def _aes_cbc_decrypt(data: bytes, key: bytes) -> bytes:
    return pkcs7_unpad(AES.new(key, AES.MODE_CBC, key[:16]).decrypt(data))


def derive_key(nonce: str) -> str:
    return "".join(KEY_1[ord(nonce[i]) % 16] for i in range(16)) + KEY_2


def make_signature(nonce: str) -> str:
    """Signature envoyée dans l'en-tête Authorization à partir du nonce en clair."""
    key = derive_key(nonce).encode()
    return base64.b64encode(_aes_cbc_encrypt(nonce.encode(), key)).decode()


def decrypt_nonce(encrypted_b64: str) -> str:
    return _aes_cbc_decrypt(base64.b64decode(encrypted_b64), KEY_1.encode()).decode()


def encrypt_nonce(nonce: str) -> str:
    """Inverse de decrypt_nonce (sert uniquement aux tests)."""
    return base64.b64encode(_aes_cbc_encrypt(nonce.encode(), KEY_1.encode())).decode()


def logic_check(value: str, nonce: str) -> str:
    """Valeur LOGIC_CHECK : sélectionne des caractères de `value` selon le nonce."""
    if len(value) < 16:
        raise ValueError("Valeur trop courte pour le calcul LOGIC_CHECK.")
    return "".join(value[ord(c) & 0xF] for c in nonce)


def enc4_key(latest_fw_version: str, logic_value_factory: str) -> bytes:
    """Clé AES des fichiers .enc4, à partir des réponses du serveur."""
    return hashlib.md5(logic_check(latest_fw_version, logic_value_factory).encode()).digest()


def enc2_key(version: str, model: str, region: str) -> bytes:
    return hashlib.md5(f"{region}:{model}:{version}".encode()).digest()


def decrypt_file(
    src: BinaryIO,
    dst: BinaryIO,
    key: bytes,
    length: int,
    on_progress: Optional[Callable[[int], None]] = None,
    chunk_size: int = 4 * 1024 * 1024,
) -> None:
    """Déchiffre un firmware (AES-ECB) en flux, sans tout charger en mémoire."""
    if length % BLOCK != 0:
        raise ValueError("Taille du fichier chiffré invalide (pas un multiple de 16).")
    if chunk_size % BLOCK != 0:
        raise ValueError("chunk_size doit être un multiple de 16.")
    cipher = AES.new(key, AES.MODE_ECB)
    remaining = length
    while remaining > 0:
        block = src.read(min(chunk_size, remaining))
        if not block:
            raise IOError("Fichier chiffré tronqué (téléchargement incomplet ?).")
        remaining -= len(block)
        plain = cipher.decrypt(block)
        if remaining == 0:
            plain = pkcs7_unpad(plain)
        dst.write(plain)
        if on_progress:
            on_progress(len(block))
