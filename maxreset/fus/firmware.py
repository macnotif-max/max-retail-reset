"""Recherche, téléchargement (avec reprise), vérification et déchiffrement du firmware officiel."""

from __future__ import annotations

import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from maxreset.fus import crypto
from maxreset.fus.client import FusClient, FusError, normalize_version

# Version du client Smart Switch annoncée au serveur.
CLIENT_VERSION = "4.3.24062_1"


@dataclass
class FirmwareInfo:
    model: str
    region: str
    version: str  # AP/CSC/CP/BL normalisé
    filename: str  # ex. SM-X230_2_20250101123456_abcd_fac.zip.enc4
    remote_path: str  # dossier distant
    size: int  # taille du fichier chiffré
    crc32: Optional[int]  # CRC32 du fichier chiffré, fourni par Samsung
    key: bytes  # clé AES de déchiffrement
    display_version: str = ""  # version lisible (ex. Android 15)

    @property
    def ap_version(self) -> str:
        return self.version.split("/")[0]

    @property
    def decrypted_name(self) -> str:
        name = self.filename
        for ext in (".enc4", ".enc2"):
            if name.endswith(ext):
                return name[: -len(ext)]
        return name


def _fusmsg(params: dict) -> bytes:
    msg = ET.Element("FUSMsg")
    hdr = ET.SubElement(msg, "FUSHdr")
    ET.SubElement(hdr, "ProtoVer").text = "1.0"
    body = ET.SubElement(msg, "FUSBody")
    put = ET.SubElement(body, "Put")
    for k, v in params.items():
        ET.SubElement(ET.SubElement(put, k), "Data").text = str(v)
    return ET.tostring(msg)


def build_inform_request(version: str, model: str, region: str, serial: str, nonce: str) -> bytes:
    params = {
        "ACCESS_MODE": 2,
        "BINARY_NATURE": 1,
        "CLIENT_PRODUCT": "Smart Switch",
        "CLIENT_VERSION": CLIENT_VERSION,
        "DEVICE_FW_VERSION": version,
        "DEVICE_LOCAL_CODE": region,
        "DEVICE_MODEL_NAME": model,
        "LOGIC_CHECK": crypto.logic_check(version, nonce),
    }
    if serial:
        # Depuis 2023-2024, Samsung exige un IMEI ou un n° de série réel pour beaucoup de modèles.
        params["DEVICE_IMEI_PUSH"] = serial
    return _fusmsg(params)


def build_init_request(filename: str, nonce: str) -> bytes:
    stem = filename.split(".")[0]
    return _fusmsg({"BINARY_FILE_NAME": filename, "LOGIC_CHECK": crypto.logic_check(stem[-16:], nonce)})


def _text(root: ET.Element, path: str) -> Optional[str]:
    el = root.find(path)
    return el.text.strip() if el is not None and el.text else None


def parse_inform_response(xml_text: str, model: str, region: str, version: str) -> FirmwareInfo:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise FusError("Réponse illisible du serveur Samsung.") from exc
    status = _text(root, "./FUSBody/Results/Status")
    if status != "200":
        from maxreset.fus.client import STATUS_MESSAGES

        raise FusError(STATUS_MESSAGES.get(status or "", f"Samsung a refusé la demande (code {status})."))

    filename = _text(root, "./FUSBody/Put/BINARY_NAME/Data")
    path = _text(root, "./FUSBody/Put/MODEL_PATH/Data")
    size = _text(root, "./FUSBody/Put/BINARY_BYTE_SIZE/Data")
    if not (filename and path and size):
        raise FusError("Réponse incomplète du serveur Samsung (fichier introuvable).")

    crc = _text(root, "./FUSBody/Put/BINARY_CRC/Data")
    latest = _text(root, "./FUSBody/Results/LATEST_FW_VERSION/Data") or version
    if filename.endswith(".enc4"):
        logic_value = _text(root, "./FUSBody/Put/LOGIC_VALUE_FACTORY/Data")
        if not logic_value:
            raise FusError("Clé de déchiffrement absente de la réponse Samsung.")
        key = crypto.enc4_key(latest, logic_value)
    else:
        key = crypto.enc2_key(version, model, region)

    return FirmwareInfo(
        model=model,
        region=region,
        version=version,
        filename=filename,
        remote_path=path,
        size=int(size),
        crc32=int(crc) if crc and crc.isdigit() else None,
        key=key,
        display_version=_text(root, "./FUSBody/Put/CURRENT_OS_VERSION/Data") or "",
    )


def get_firmware_info(client: FusClient, model: str, region: str, version: str, serial: str) -> FirmwareInfo:
    version = normalize_version(version)
    req = build_inform_request(version, model, region, serial, client.nonce)
    resp = client.request("NF_DownloadBinaryInform.do", req)
    info = parse_inform_response(resp, model, region, version)
    if model.upper() not in info.filename.upper():
        raise FusError(
            f"Sécurité : Samsung a proposé le fichier « {info.filename} » qui ne correspond pas au modèle {model}. Arrêt."
        )
    return info


def file_crc32(path: Path, on_progress: Optional[Callable[[int], None]] = None) -> int:
    crc = 0
    with open(path, "rb") as f:
        while chunk := f.read(4 * 1024 * 1024):
            crc = zlib.crc32(chunk, crc)
            if on_progress:
                on_progress(len(chunk))
    return crc & 0xFFFFFFFF


def download(
    client: FusClient,
    info: FirmwareInfo,
    dest_encrypted: Path,
    on_position: Optional[Callable[[int], None]] = None,
    attempts: int = 5,
) -> None:
    """Télécharge le fichier chiffré. Reprend là où il s'était arrêté si la connexion coupe.

    `on_position` reçoit le nombre total d'octets déjà présents sur le disque.
    """
    client.request("NF_DownloadBinaryInitForMass.do", build_init_request(info.filename, client.nonce))
    remote = info.remote_path + info.filename
    last_error: Optional[Exception] = None

    for _ in range(attempts):
        start = dest_encrypted.stat().st_size if dest_encrypted.exists() else 0
        if start > info.size:
            dest_encrypted.unlink()
            start = 0
        if start == info.size:
            return
        try:
            r = client.open_download(remote, start)
            if start and r.status_code != 206:  # Le serveur ne sait pas reprendre : on recommence.
                start = 0
            pos = start
            if on_position:
                on_position(pos)
            with open(dest_encrypted, "ab" if start else "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)
                        pos += len(chunk)
                        if on_position:
                            on_position(pos)
            if dest_encrypted.stat().st_size == info.size:
                return
        except (OSError, FusError) as exc:  # Coupure réseau : on réessaie avec reprise.
            last_error = exc
    raise FusError(
        "Le téléchargement n'a pas pu aboutir après plusieurs essais. Vérifiez Internet et relancez : "
        "il reprendra là où il s'était arrêté."
    ) from last_error


def verify_encrypted(info: FirmwareInfo, path: Path, on_progress=None) -> None:
    size = path.stat().st_size
    if size != info.size:
        raise FusError(f"Taille du fichier incorrecte ({size} au lieu de {info.size}).")
    if info.crc32 is not None:
        crc = file_crc32(path, on_progress)
        if crc != info.crc32:
            path.unlink(missing_ok=True)
            raise FusError("Le fichier téléchargé est corrompu (contrôle CRC). Il a été supprimé, relancez.")


def decrypt(info: FirmwareInfo, src: Path, dst: Path, on_progress=None) -> None:
    tmp = dst.with_suffix(dst.suffix + ".part")
    with open(src, "rb") as fin, open(tmp, "wb") as fout:
        crypto.decrypt_file(fin, fout, info.key, src.stat().st_size, on_progress)
    tmp.replace(dst)
