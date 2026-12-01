"""Hachage de mots de passe (scrypt, bibliothèque standard) et jetons JWT."""
from __future__ import annotations

import hashlib
import hmac
import os
import time

import jwt  # PyJWT

from .. import config

_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P)
    return f"scrypt${salt.hex()}${dk.hex()}"


_DUMMY_HASH: str | None = None


def burn_password_check(password: str) -> None:
    """Dépense le même temps de calcul qu'une vraie vérification (compte inexistant).

    Évite de révéler par le temps de réponse si un identifiant existe.
    """
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(os.urandom(8).hex())
    verify_password(password, _DUMMY_HASH)


def validate_password(password: str, username: str = "") -> str | None:
    """Politique minimale : retourne un message d'erreur, ou None si le mot de passe convient."""
    if len(password) < config.MIN_PASSWORD_LEN:
        return f"Le mot de passe doit contenir au moins {config.MIN_PASSWORD_LEN} caractères."
    if username and password.lower() == username.lower():
        return "Le mot de passe ne doit pas être identique à l'identifiant."
    if len(set(password)) < 4:
        return "Le mot de passe est trop répétitif."
    if password.lower() in _COMMON:
        return "Mot de passe trop courant : choisissez-en un autre."
    return None


_COMMON = {"password", "motdepasse", "12345678", "123456789", "azertyuiop", "qwertyuiop",
           "password1", "motdepasse1", "azerty123", "11111111", "00000000"}


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, hash_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        dk = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=_N, r=_R, p=_P)
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


def create_token(username: str, role: str, account_id: int) -> str:
    now = int(time.time())
    payload = {"sub": username, "role": role, "uid": account_id,
               "iat": now, "exp": now + config.TOKEN_TTL_MIN * 60}
    return jwt.encode(payload, config.SECRET_KEY, algorithm="HS256")


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, config.SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
