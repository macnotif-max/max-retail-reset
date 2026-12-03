"""Pilote USB Samsung (nécessaire pour que Windows « voie » la tablette en mode téléchargement)."""

from __future__ import annotations

import os
import subprocess
import webbrowser

# Page officielle Samsung du pilote USB pour Windows.
SAMSUNG_DRIVER_PAGE = "https://developer.samsung.com/android-usb-driver"


def is_installed() -> bool:
    """Vrai si le pilote Samsung (ssudbus / ssudmdm) est présent dans Windows."""
    if os.name != "nt":
        return True
    try:
        out = subprocess.run(
            ["pnputil", "/enum-drivers"],
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.lower()
        return "ssudbus" in out or "ssudmdm" in out or "samsung electronics" in out
    except Exception:
        return False


def open_download_page() -> None:
    webbrowser.open(SAMSUNG_DRIVER_PAGE)
