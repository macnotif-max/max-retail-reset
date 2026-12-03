"""Dossiers de travail de l'application (tout reste sur le PC de l'utilisateur)."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "MaxRetailReset"


def base_dir() -> Path:
    """%LOCALAPPDATA%\\MaxRetailReset sous Windows, ~/.maxretailreset ailleurs."""
    override = os.environ.get("MAXRESET_HOME")
    if override:
        root = Path(override)
    elif os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        root = Path(os.environ["LOCALAPPDATA"]) / APP_NAME
    else:
        root = Path.home() / ".maxretailreset"
    root.mkdir(parents=True, exist_ok=True)
    return root


def firmware_dir() -> Path:
    d = base_dir() / "firmwares"
    d.mkdir(parents=True, exist_ok=True)
    return d


def logs_dir() -> Path:
    d = base_dir() / "journaux"
    d.mkdir(parents=True, exist_ok=True)
    return d


def tools_dir() -> Path:
    d = base_dir() / "outils"
    d.mkdir(parents=True, exist_ok=True)
    return d
