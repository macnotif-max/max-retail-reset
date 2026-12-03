"""Journal des tablettes traitées : un fichier CSV lisible dans Excel, une ligne par tentative."""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from maxreset import paths

COLUMNS = [
    "date",
    "numero_serie",
    "modele",
    "region_csc",
    "firmware_avant",
    "firmware_installe",
    "resultat",
    "retail_mode_revenu",
    "remarque",
    "version_outil",
]


@dataclass
class Entry:
    numero_serie: str = ""
    modele: str = ""
    region_csc: str = ""
    firmware_avant: str = ""
    firmware_installe: str = ""
    resultat: str = "ABANDON"  # SUCCES / ECHEC / ABANDON / BLOQUE_SAMSUNG
    retail_mode_revenu: str = ""  # oui / non / inconnu
    remarque: str = ""
    version_outil: str = ""
    date: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


def journal_path() -> Path:
    return paths.base_dir() / "journal_tablettes.csv"


def append(entry: Entry, path: Path | None = None) -> Path:
    path = path or journal_path()
    new_file = not path.exists()
    # utf-8-sig + « ; » : Excel français ouvre le fichier correctement (accents, colonnes).
    with open(path, "a", newline="", encoding="utf-8-sig" if new_file else "utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, delimiter=";")
        if new_file:
            w.writeheader()
        w.writerow({k: v for k, v in asdict(entry).items() if k in COLUMNS})
    return path
