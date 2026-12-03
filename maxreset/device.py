"""Détection de la tablette Samsung branchée en USB (Windows).

- En mode téléchargement, avec le pilote USB Samsung, la tablette apparaît comme un port COM
  « SAMSUNG Mobile USB Modem » (identifiant USB 04E8:685D). C'est ce port qu'utilise Odin.
- On peut alors lui demander poliment ses informations (commande « DVIF ») : modèle, version
  du firmware, code région… Cette lecture ne modifie RIEN sur la tablette.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from typing import Optional

SAMSUNG_VID = 0x04E8
DOWNLOAD_MODE_PID = 0x685D
# Identifiants vus quand la tablette est allumée normalement (MTP, ADB, modem…).
NORMAL_MODE_PIDS = {0x6860, 0x6861, 0x6863, 0x6864, 0x6865, 0x6866}

MODEL_RE = re.compile(r"^SM-[A-Z][0-9]{3,4}[A-Z0-9]{0,4}$")


def normalize_model(raw: str) -> str:
    m = raw.strip().upper().replace(" ", "")
    if m and not m.startswith("SM-"):
        m = "SM-" + m.lstrip("-")
    return m


def model_problem(model: str) -> Optional[str]:
    if not MODEL_RE.match(model):
        return (
            "Format de modèle non reconnu. Il ressemble à « SM-X230 » (SM- puis une lettre et des chiffres). "
            "Il est écrit dans Paramètres > À propos de la tablette, ou au dos / sur la boîte."
        )
    return None


SERIAL_RE = re.compile(r"^[A-Z0-9]{8,15}$")


def normalize_serial(raw: str) -> str:
    return re.sub(r"[\s\-]", "", raw).upper()


def serial_problem(serial: str) -> Optional[str]:
    if not SERIAL_RE.match(serial):
        return (
            "Numéro de série invalide. Il fait 11 caractères (lettres et chiffres, ex. R9XXXXXXXXX). "
            "Il est écrit dans Paramètres > À propos de la tablette, sur la boîte ou sur l'étiquette."
        )
    return None


@dataclass
class UsbDevice:
    pid: int
    name: str
    port: Optional[str] = None  # ex. COM5


@dataclass
class DeviceInfo:
    """Informations lues sur la tablette en mode téléchargement (si elle accepte de répondre)."""

    raw: dict = field(default_factory=dict)

    @property
    def model(self) -> Optional[str]:
        v = self.raw.get("MODEL")
        return normalize_model(v) if v else None

    @property
    def firmware(self) -> Optional[str]:
        return self.raw.get("FWVER")

    @property
    def sales_code(self) -> Optional[str]:
        return self.raw.get("SALES")

    @property
    def serial(self) -> Optional[str]:
        return self.raw.get("UN") or self.raw.get("SN")


def parse_devinfo(text: str) -> DeviceInfo:
    """Analyse la réponse DVIF : '@#BEGIN_DEVINFO#@MODEL=SM-X230;FWVER=…;@#END_DEVINFO#@'."""
    body = text
    if "@#BEGIN_DEVINFO#@" in body:
        body = body.split("@#BEGIN_DEVINFO#@", 1)[1]
    body = body.split("@#END_DEVINFO#@", 1)[0]
    raw: dict = {}
    for part in body.replace("\n", ";").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip():
                raw[k.strip().upper()] = v.strip()
    return DeviceInfo(raw=raw)


def _pid_from_hwid(hwid: str) -> Optional[int]:
    m = re.search(r"PID[_:]([0-9A-F]{4})", hwid.upper())
    return int(m.group(1), 16) if m else None


def list_samsung_devices() -> list[UsbDevice]:
    """Liste les appareils Samsung branchés (Windows : via le gestionnaire de périphériques)."""
    devices: list[UsbDevice] = []
    # 1) Ports COM (mode téléchargement avec pilote Samsung installé).
    try:
        from serial.tools import list_ports

        for p in list_ports.comports():
            if p.vid == SAMSUNG_VID and p.pid is not None:
                devices.append(UsbDevice(pid=p.pid, name=p.description or "Samsung", port=p.device))
    except Exception:
        pass
    if os.name != "nt":
        return devices
    # 2) Tous les périphériques USB Samsung (même sans pilote installé).
    ps = (
        "Get-CimInstance Win32_PnPEntity | Where-Object { $_.DeviceID -like 'USB\\VID_04E8*' } | "
        "Select-Object DeviceID, Name, Status | ConvertTo-Json -Compress"
    )
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.strip()
        if out:
            items = json.loads(out)
            if isinstance(items, dict):
                items = [items]
            known = {(d.pid, d.port) for d in devices}
            for it in items:
                pid = _pid_from_hwid(it.get("DeviceID", ""))
                if pid is not None and not any(k[0] == pid for k in known):
                    devices.append(UsbDevice(pid=pid, name=it.get("Name") or "Samsung"))
                    known.add((pid, None))
    except Exception:
        pass
    return devices


def find_download_mode() -> Optional[UsbDevice]:
    for d in list_samsung_devices():
        if d.pid == DOWNLOAD_MODE_PID:
            return d
    return None


def is_connected_normal_mode() -> bool:
    return any(d.pid in NORMAL_MODE_PIDS for d in list_samsung_devices())


def read_device_info(port: str, timeout: float = 4.0) -> Optional[DeviceInfo]:
    """Demande ses infos à la tablette en mode téléchargement. Lecture seule ; None si pas de réponse.

    ⚠ À valider sur une vraie tablette : toutes les versions de bootloader ne répondent pas.
    """
    try:
        import serial

        with serial.Serial(port, 115200, timeout=0.5, write_timeout=2) as s:
            s.reset_input_buffer()
            s.write(b"DVIF")
            s.flush()
            buf = b""
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                buf += s.read(512)
                if b"@#END_DEVINFO#@" in buf:
                    break
        text = buf.decode("ascii", errors="replace")
        if "DEVINFO" not in text:
            return None
        info = parse_devinfo(text)
        return info if info.raw else None
    except Exception:
        return None
