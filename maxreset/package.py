"""Préparation du firmware déchiffré : extraction, contrôle d'intégrité, sélection BL/AP/CP/CSC,
et contrôles de sécurité (bon modèle, pas de retour arrière du bootloader)."""

from __future__ import annotations

import hashlib
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional


class PackageError(Exception):
    pass


@dataclass
class FlashFiles:
    bl: Path
    ap: Path
    cp: Optional[Path]  # Absent sur les tablettes Wi-Fi : c'est normal.
    csc: Path  # CSC complet (efface tout) — jamais HOME_CSC.

    def as_list(self) -> list[tuple[str, Path]]:
        items = [("BL", self.bl), ("AP", self.ap)]
        if self.cp:
            items.append(("CP", self.cp))
        items.append(("CSC", self.csc))
        return items


def extract(zip_path: Path, out_dir: Path, on_progress: Optional[Callable[[int], None]] = None) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    try:
        with zipfile.ZipFile(zip_path) as z:
            for member in z.infolist():
                name = Path(member.filename).name  # Pas de sous-dossiers ni de chemins piégés.
                if member.is_dir() or not name:
                    continue
                target = out_dir / name
                if target.exists() and target.stat().st_size == member.file_size:
                    if on_progress:
                        on_progress(member.compress_size)
                    extracted.append(target)
                    continue
                tmp = target.with_suffix(target.suffix + ".part")
                with z.open(member) as src, open(tmp, "wb") as dst:  # zipfile vérifie le CRC à la lecture
                    while chunk := src.read(4 * 1024 * 1024):
                        dst.write(chunk)
                    if on_progress:
                        on_progress(member.compress_size)
                tmp.replace(target)
                extracted.append(target)
    except zipfile.BadZipFile as exc:
        raise PackageError("Le firmware déchiffré est illisible (archive ZIP invalide). Mauvaise clé ?") from exc
    return extracted


_MD5_TRAILER = re.compile(rb"([0-9a-fA-F]{32})  ([^\n/\\]+)\n?$")


def verify_tar_md5(path: Path, on_progress: Optional[Callable[[int], None]] = None) -> None:
    """Les fichiers *.tar.md5 contiennent leur propre empreinte MD5 à la fin : on la vérifie."""
    size = path.stat().st_size
    with open(path, "rb") as f:
        tail_len = min(size, 1024)
        f.seek(size - tail_len)
        tail = f.read()
        m = _MD5_TRAILER.search(tail)
        if not m:
            raise PackageError(f"{path.name} : empreinte de contrôle absente, fichier suspect.")
        trailer_len = len(tail) - m.start()
        payload = size - trailer_len
        f.seek(0)
        h = hashlib.md5()
        remaining = payload
        while remaining > 0:
            chunk = f.read(min(8 * 1024 * 1024, remaining))
            if not chunk:
                break
            h.update(chunk)
            remaining -= len(chunk)
            if on_progress:
                on_progress(len(chunk))
    if h.hexdigest().lower() != m.group(1).decode().lower():
        raise PackageError(f"{path.name} est corrompu (contrôle MD5 échoué). Relancez le téléchargement.")


def select_files(files: list[Path]) -> FlashFiles:
    def pick(prefix: str) -> list[Path]:
        return [p for p in files if p.name.upper().startswith(prefix) and p.name.lower().endswith(".tar.md5")]

    bl, ap, cp = pick("BL_"), pick("AP_"), pick("CP_")
    csc = pick("CSC_")  # « HOME_CSC_… » ne commence pas par « CSC_ » : il est donc exclu.
    for label, found in (("BL", bl), ("AP", ap), ("CSC", csc)):
        if len(found) != 1:
            raise PackageError(f"Fichier {label} introuvable ou en double dans le firmware : arrêt par sécurité.")
    if len(cp) > 1:
        raise PackageError("Plusieurs fichiers CP trouvés : arrêt par sécurité.")
    return FlashFiles(bl=bl[0], ap=ap[0], cp=cp[0] if cp else None, csc=csc[0])


def model_code(model: str) -> str:
    """SM-X230 → X230 (préfixe des numéros de version Samsung)."""
    return model.upper().removeprefix("SM-")


def check_matches_model(flash: FlashFiles, model: str, zip_name: str) -> None:
    """Refuse tout firmware qui ne porte pas le code du modèle attendu."""
    code = model_code(model)
    # Le nom du fichier doit contenir au moins le code du modèle (X230), avec ou sans « SM- ».
    if code not in zip_name.upper():
        raise PackageError(f"Le firmware « {zip_name} » ne correspond pas au modèle {model}. Arrêt.")
    for label, p in flash.as_list():
        # Ex. AP_X230XXU1AYB2_X230XXU1AYB2_MQB…tar.md5
        if f"_{code}" not in p.name.upper():
            raise PackageError(f"Le fichier {label} ({p.name}) n'est pas prévu pour {model}. Arrêt.")


def binary_revision(version: str) -> Optional[int]:
    """Révision du bootloader (« bit ») d'une version Samsung : X230XXU1AYB2 → 1, X520XXS3BXK1 → 3."""
    v = version.split("/")[0].strip().upper()
    if len(v) < 6:
        return None
    ch = v[-5]
    return int(ch, 36) if ch.isalnum() else None


def check_no_downgrade(device_fw: Optional[str], new_fw: str) -> None:
    """Samsung interdit de revenir à un bootloader plus ancien : on refuse avant d'essayer."""
    if not device_fw:
        return
    cur, new = binary_revision(device_fw), binary_revision(new_fw)
    if cur is not None and new is not None and new < cur:
        raise PackageError(
            f"Le firmware proposé (révision {new}) est plus ancien que celui de la tablette (révision {cur}). "
            "Le flash serait refusé par la tablette : arrêt."
        )

