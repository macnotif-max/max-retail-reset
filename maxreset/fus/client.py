"""Dialogue HTTP avec les serveurs officiels Samsung."""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from typing import Optional

import requests

from maxreset.fus import crypto

FUS_URL = "https://neofussvr.sslcs.cdngc.net/"
DOWNLOAD_URL = "http://cloud-neofussvr.samsungmobile.com/NF_DownloadBinaryForMass.do"
VERSION_URL = "https://fota-cloud-dn.ospserver.net/firmware/{region}/{model}/version.xml"
USER_AGENT = "Kies2.0_FUS"


class FusError(Exception):
    """Erreur côté serveur Samsung, avec un message lisible en français."""


# Codes d'état FUS connus → explication pour un non-technicien.
STATUS_MESSAGES = {
    "400": "Le serveur Samsung a refusé la demande (paramètres invalides).",
    "401": "Le serveur Samsung a refusé l'authentification. Réessayez dans quelques minutes.",
    "403": "Le serveur Samsung refuse l'accès à ce firmware.",
    "404": "Aucun firmware trouvé pour ce modèle et cette région.",
    "408": (
        "Samsung exige un numéro de série / IMEI valide pour ce modèle et cette région. "
        "Vérifiez le numéro de série saisi (il doit être celui de CETTE tablette) et la région (CSC)."
    ),
}


def _retry(fn, attempts: int = 4, base_delay: float = 2.0):
    last: Optional[Exception] = None
    for i in range(attempts):
        try:
            return fn()
        except (requests.ConnectionError, requests.Timeout) as exc:
            last = exc
            time.sleep(base_delay * (2**i))
    raise FusError(
        "Impossible de joindre les serveurs Samsung. Vérifiez la connexion Internet du PC, puis réessayez."
    ) from last


class FusClient:
    def __init__(self, session: Optional[requests.Session] = None):
        self.http = session or requests.Session()
        self.http.headers["User-Agent"] = USER_AGENT
        self.encnonce = ""
        self.nonce = ""
        self.signature = ""
        self.sessid = ""
        self.request("NF_DownloadGenerateNonce.do")

    def _auth(self, with_nonce: bool = False) -> str:
        nonce = self.encnonce if with_nonce else ""
        return (
            f'FUS nonce="{nonce}", signature="{self.signature}", '
            'nc="", type="", realm="", newauth="1"'
        )

    def request(self, path: str, data: bytes | str = b"") -> str:
        def do():
            return self.http.post(
                FUS_URL + path,
                data=data,
                headers={"Authorization": self._auth()},
                cookies={"JSESSIONID": self.sessid} if self.sessid else None,
                timeout=60,
            )

        r = _retry(do)
        if "NONCE" in r.headers:
            self.encnonce = r.headers["NONCE"]
            self.nonce = crypto.decrypt_nonce(self.encnonce)
            self.signature = crypto.make_signature(self.nonce)
        if "JSESSIONID" in r.cookies:
            self.sessid = r.cookies["JSESSIONID"]
        if r.status_code >= 400:
            raise FusError(STATUS_MESSAGES.get(str(r.status_code), f"Erreur serveur Samsung (HTTP {r.status_code})."))
        return r.text

    def open_download(self, remote_path: str, start: int = 0) -> requests.Response:
        headers = {"Authorization": self._auth(with_nonce=True)}
        if start > 0:
            headers["Range"] = f"bytes={start}-"

        def do():
            return self.http.get(
                DOWNLOAD_URL, params={"file": remote_path}, headers=headers, stream=True, timeout=60
            )

        r = _retry(do)
        if r.status_code not in (200, 206):
            raise FusError(f"Le téléchargement a été refusé par Samsung (HTTP {r.status_code}).")
        return r


def fetch_latest_version(model: str, region: str, session: Optional[requests.Session] = None) -> str:
    """Dernière version publiée pour (modèle, région), ex. 'X230XXU1AYB2/X230OXM1AYB2/X230XXU1AYB2/X230XXU1AYB2'."""
    http = session or requests.Session()

    def do():
        return http.get(VERSION_URL.format(region=region, model=model), timeout=30)

    r = _retry(do)
    if r.status_code == 403:
        raise FusError("Samsung refuse l'accès à sa liste publique des versions.")
    if r.status_code == 404:
        raise FusError(f"Samsung ne publie aucun firmware pour {model} en région {region}.")
    r.raise_for_status()
    try:
        root = ET.fromstring(r.content)
    except ET.ParseError as exc:
        raise FusError("Réponse illisible du serveur Samsung (liste des versions).") from exc
    latest = root.find("./firmware/version/latest")
    if latest is None or not (latest.text or "").strip():
        raise FusError(f"Aucune version disponible pour {model} en région {region}.")
    return normalize_version(latest.text.strip())


def normalize_version(code: str) -> str:
    """Toujours 4 parties : AP/CSC/CP/BL (CP vide → on recopie AP, comme Smart Switch)."""
    parts = code.split("/")
    if len(parts) == 3:
        parts.append(parts[0])
    if len(parts) != 4:
        raise FusError(f"Numéro de version inattendu : {code}")
    if parts[2] == "":
        parts[2] = parts[0]
    return "/".join(parts)
