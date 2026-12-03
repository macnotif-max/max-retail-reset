"""Installation et mise à jour automatiques (Windows, version .exe uniquement).

- Premier lancement depuis « Téléchargements » : le programme se copie dans
  %LOCALAPPDATA%\\MaxRetailReset et crée un raccourci « Max Retail Reset » sur le Bureau.
- À chaque démarrage : s'il existe une version plus récente sur GitHub, il propose de l'installer.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from maxreset import __version__, paths, ui

REPO = "macnotif-max/max-retail-reset"
LATEST_API = f"https://api.github.com/repos/{REPO}/releases/latest"
EXE_NAME = "MaxRetailReset.exe"
SHORTCUT_NAME = "Max Retail Reset"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def parse_version(v: str) -> Optional[tuple[int, ...]]:
    v = v.strip().lstrip("vV")
    try:
        return tuple(int(x) for x in v.split("."))
    except ValueError:
        return None


def is_newer(remote: str, local: str) -> bool:
    r, l = parse_version(remote), parse_version(local)
    return bool(r and l and r > l)


def _active() -> bool:
    return os.name == "nt" and getattr(sys, "frozen", False)


def installed_exe() -> Path:
    return paths.base_dir() / EXE_NAME


def _unblock(path: Path) -> None:
    """Retire la marque « téléchargé d'Internet » de notre propre programme (comme Unblock-File)."""
    try:
        os.remove(str(path) + ":Zone.Identifier")
    except OSError:
        pass


def create_shortcut(target: Path) -> bool:
    ps = (
        "$d=[Environment]::GetFolderPath('Desktop');"
        f"$l=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d '{SHORTCUT_NAME}.lnk'));"
        f"$l.TargetPath='{target}';$l.WorkingDirectory='{target.parent}';"
        "$l.Description='Réinitialiser une tablette Samsung de démonstration';$l.Save()"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps], check=True, timeout=30, capture_output=True,
            creationflags=_NO_WINDOW,
        )
        return True
    except Exception:
        return False


def cleanup_old() -> None:
    old = installed_exe().with_suffix(".old")
    try:
        old.unlink(missing_ok=True)
    except OSError:
        pass


def ensure_installed() -> None:
    """Si on tourne depuis ailleurs (ex. Téléchargements), on s'installe proprement."""
    if not _active():
        return
    cleanup_old()
    current = Path(sys.executable).resolve()
    target = installed_exe()
    if current == target.resolve():
        return
    try:
        shutil.copyfile(current, target)
        _unblock(target)
    except OSError:
        # Une autre fenêtre de l'assistant est peut-être ouverte : on continue sans installer.
        return
    if create_shortcut(target):
        ui.ok("Installé ! Un raccourci « Max Retail Reset » a été créé sur le Bureau.")
        ui.info("La prochaine fois, utilisez ce raccourci. Le fichier téléchargé peut être supprimé.")


def _download(url: str, dest: Path) -> None:
    import requests

    with requests.get(url, stream=True, timeout=60, headers={"User-Agent": "MaxRetailReset"}) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1024 * 1024):
                f.write(chunk)


def check_for_update(manual: bool = False) -> None:
    """Propose la mise à jour si une version plus récente est publiée.

    Au démarrage (manual=False) : prévient seulement s'il y a une nouvelle version, sans l'installer.
    Depuis le menu (manual=True, après le code admin) : installe, ou dit qu'on est à jour.
    """
    if not _active() or not parse_version(__version__):
        if manual:
            ui.info("La mise à jour automatique fonctionne uniquement avec le programme installé (MaxRetailReset.exe).")
        return
    if manual:
        ui.info("Recherche d'une nouvelle version…")
    try:
        import requests

        rel = requests.get(LATEST_API, timeout=10, headers={"User-Agent": "MaxRetailReset"}).json()
        tag = rel.get("tag_name", "")
        assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
    except Exception:
        if manual:
            ui.warn("Impossible de vérifier les mises à jour : vérifiez la connexion Internet du PC.")
        return
    if not is_newer(tag, __version__) or EXE_NAME not in assets or EXE_NAME + ".sha256" not in assets:
        if manual:
            ui.ok(f"Vous avez déjà la dernière version (v{__version__}).")
        return

    ui.info("")
    ui.warn(f"Une nouvelle version est disponible : {tag} (vous avez v{__version__}).")
    if not manual:
        # Au démarrage on prévient seulement : l'installation se fait depuis le menu (code admin).
        ui.info("Pour l'installer : menu « Mettre à jour le logiciel » (code administrateur).")
        return
    target = installed_exe()
    new = target.with_suffix(".new")
    try:
        ui.info("Téléchargement de la mise à jour…")
        _download(assets[EXE_NAME], new)
        import requests

        expected = requests.get(assets[EXE_NAME + ".sha256"], timeout=30).text.split()[0].lower()
        if hashlib.sha256(new.read_bytes()).hexdigest() != expected:
            raise IOError("empreinte SHA-256 différente")
        # Windows autorise à renommer un programme en cours d'exécution.
        if target.exists():
            target.replace(target.with_suffix(".old"))
        new.replace(target)
        _unblock(target)
        create_shortcut(target)
    except Exception as e:
        new.unlink(missing_ok=True)
        ui.warn(f"Mise à jour impossible ({e}). On continue avec la version actuelle.")
        return
    ui.ok(f"Mise à jour {tag} installée. Redémarrage de l'assistant…")
    subprocess.Popen([str(target), *sys.argv[1:]], creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    sys.exit(0)
