"""Code administrateur : protège les actions sensibles (réinitialiser une tablette, mettre à jour).

Le code est choisi au premier lancement. Seule son empreinte (PBKDF2-SHA256 salée) est enregistrée,
sur ce PC uniquement (%LOCALAPPDATA%\\MaxRetailReset\\admin.json) — jamais le code lui-même, jamais sur GitHub.
"""

from __future__ import annotations

import getpass
import hashlib
import hmac
import json
import os
from pathlib import Path
from typing import Optional

from maxreset import paths, ui

ITERATIONS = 200_000
MAX_TRIES = 3


def admin_file() -> Path:
    return paths.base_dir() / "admin.json"


def _hash(code: str, salt: bytes, iterations: int = ITERATIONS) -> str:
    return hashlib.pbkdf2_hmac("sha256", code.encode(), salt, iterations).hex()


def code_problem(code: str) -> Optional[str]:
    if not code.isdigit() or not 4 <= len(code) <= 8:
        return "Le code doit contenir de 4 à 8 chiffres."
    if len(set(code)) == 1 or code in "0123456789" or code in "9876543210":
        return "Code trop facile à deviner (ex. 0000 ou 1234). Choisissez-en un autre."
    return None


def is_configured() -> bool:
    return admin_file().exists()


def save_code(code: str) -> None:
    salt = os.urandom(16)
    data = {"salt": salt.hex(), "iterations": ITERATIONS, "hash": _hash(code, salt)}
    admin_file().write_text(json.dumps(data), encoding="utf-8")


def check_code(code: str) -> bool:
    try:
        data = json.loads(admin_file().read_text(encoding="utf-8"))
        expected = _hash(code, bytes.fromhex(data["salt"]), int(data["iterations"]))
        return hmac.compare_digest(expected, data["hash"])
    except (OSError, ValueError, KeyError):
        return False


def _secret_input(prompt: str) -> str:
    return getpass.getpass(f"\n  ? {prompt} (les chiffres ne s'affichent pas) : ").strip()


def setup(first_time: bool = True) -> None:
    """Choix (ou changement) du code administrateur."""
    print()
    if first_time:
        ui.info(ui.bold("Premier lancement : choisissez votre CODE ADMINISTRATEUR."))
        ui.info("Il sera demandé pour réinitialiser une tablette et pour mettre à jour le logiciel.")
    ui.info("4 à 8 chiffres. Notez-le dans un endroit sûr.")
    while True:
        code = _secret_input("Nouveau code administrateur")
        problem = code_problem(code)
        if problem:
            ui.warn(problem)
            continue
        if _secret_input("Retapez le code pour confirmer") != code:
            ui.warn("Les deux codes ne sont pas identiques. Recommencez.")
            continue
        save_code(code)
        ui.ok("Code administrateur enregistré.")
        return


class Session:
    """Une fois le bon code saisi, l'accès admin reste ouvert jusqu'à la fermeture du logiciel."""

    def __init__(self) -> None:
        self.unlocked = False

    def require(self, action: str) -> bool:
        if self.unlocked:
            return True
        if not is_configured():
            setup(first_time=True)
            self.unlocked = True
            return True
        ui.info(f"« {action} » est réservé à l'administrateur.")
        for attempt in range(1, MAX_TRIES + 1):
            if check_code(_secret_input("Code administrateur")):
                self.unlocked = True
                ui.ok("Accès administrateur ouvert (jusqu'à la fermeture du logiciel).")
                return True
            left = MAX_TRIES - attempt
            ui.warn("Code incorrect." + (f" Encore {left} essai(s)." if left else ""))
        ui.error("Accès refusé.")
        return False
