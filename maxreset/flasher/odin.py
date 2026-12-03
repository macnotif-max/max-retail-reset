"""Flash guidé avec Odin (outil Samsung utilisé par les réparateurs).

L'assistant : trouve Odin, l'ouvre, copie chaque chemin de fichier dans le presse-papiers et
explique chaque clic. L'utilisateur n'a qu'à coller (Ctrl+V) et cliquer.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Optional

from maxreset import paths, ui
from maxreset.package import FlashFiles


def odin_dir() -> Path:
    d = paths.tools_dir() / "odin"
    d.mkdir(parents=True, exist_ok=True)
    return d


def find_odin() -> Optional[Path]:
    candidates = list(odin_dir().rglob("Odin*.exe"))
    candidates.sort(key=lambda p: p.name, reverse=True)  # La version la plus récente d'abord.
    return candidates[0] if candidates else None


def copy_to_clipboard(text: str) -> bool:
    if os.name != "nt":
        return False
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $input"],
            input=text,
            text=True,
            timeout=10,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True
    except Exception:
        return False


def ensure_odin() -> Optional[Path]:
    """Trouve Odin, ou explique comment le mettre en place. Renvoie None si l'utilisateur abandonne."""
    while True:
        exe = find_odin()
        if exe:
            ui.ok(f"Odin trouvé : {exe.name}")
            return exe
        ui.warn("Odin n'est pas encore installé sur ce PC.")
        ui.info("Odin est l'outil de Samsung pour installer un firmware. Il n'est pas distribué")
        ui.info("officiellement par Samsung, c'est pourquoi il n'est pas inclus automatiquement.")
        ui.info("")
        ui.info("Ce qu'il faut faire (une seule fois par PC) :")
        ui.bullet("Récupérez le fichier « Odin3 » (ex. Odin3_v3.14.4.zip) — celui que votre patron utilise déjà.")
        ui.bullet("Décompressez-le dans le dossier qui va s'ouvrir.")
        ui.info(f"Dossier : {odin_dir()}")
        if os.name == "nt":
            os.startfile(odin_dir())  # type: ignore[attr-defined]
        if not ui.yes_no("C'est fait ? (« n » pour abandonner)", default=True):
            return None


def guided_flash(files: FlashFiles) -> bool:
    """Accompagne l'utilisateur clic par clic. Renvoie True si l'utilisateur voit « PASS »."""
    exe = ensure_odin()
    if not exe:
        return False

    ui.info("J'ouvre Odin. Une fenêtre va apparaître (Windows peut demander l'autorisation : répondez Oui).")
    try:
        if os.name == "nt":
            os.startfile(exe)  # type: ignore[attr-defined]
    except OSError:
        ui.warn(f"Ouverture impossible automatiquement. Ouvrez-le vous-même : {exe}")
    ui.pause("Quand la fenêtre Odin est ouverte, appuyez sur Entrée.")

    ui.info("Dans Odin, en haut à gauche, une case doit être colorée (bleue ou jaune) avec « COM… » :")
    ui.info("cela veut dire qu'Odin voit la tablette.")
    if not ui.yes_no("Voyez-vous cette case « COM » colorée ?", default=True):
        ui.error("Odin ne voit pas la tablette. Débranchez/rebranchez le câble USB (port à l'arrière du PC),")
        ui.error("vérifiez que la tablette est toujours sur l'écran bleu « Downloading », puis relancez l'assistant.")
        return False

    ui.info("")
    ui.info(ui.bold("1) Onglet « Options » d'Odin :"))
    ui.bullet("« Auto Reboot » : COCHÉ")
    ui.bullet("« F. Reset Time » : COCHÉ")
    ui.bullet(ui.red("« Re-Partition » : DÉCOCHÉ (très important)"))
    ui.bullet("Ne touchez PAS à l'onglet « Pit ».")
    ui.pause("Options vérifiées ? Entrée pour continuer.")

    ui.info("")
    ui.info(ui.bold("2) On charge les fichiers un par un :"))
    for label, path in files.as_list():
        copied = copy_to_clipboard(str(path))
        ui.info("")
        ui.info(f"   Bouton « {label} » d'Odin → une fenêtre s'ouvre.")
        if copied:
            ui.info("   Le chemin du fichier est DÉJÀ COPIÉ : cliquez dans la case « Nom du fichier »,")
            ui.info("   faites Ctrl+V puis « Ouvrir ».")
        else:
            ui.info(f"   Choisissez ce fichier : {path}")
        ui.info(f"   ({path.name})")
        ui.info("   Odin peut mettre 1 à 2 minutes à vérifier un gros fichier (surtout AP) : attendez.")
        ui.pause(f"Fichier {label} chargé ? Entrée pour passer au suivant.")
    if files.cp is None:
        ui.info("")
        ui.info("   Pas de fichier CP : c'est normal pour une tablette Wi-Fi. Laissez CP vide.")

    ui.info("")
    ui.info(ui.bold("3) Vérification avant de lancer :"))
    ui.bullet("Les cases BL, AP, CSC sont cochées et remplies (et CP si présent).")
    ui.bullet("Dans CSC, le nom commence par « CSC_ » (et PAS « HOME_CSC_ »).")
    ui.bullet("« Re-Partition » est décoché.")
    ui.pause("Tout est bon ? Entrée.")

    ui.info("")
    ui.info(ui.bold("4) Cliquez sur « Start »."))
    ui.warn("Ne débranchez RIEN et ne touchez pas la tablette pendant l'installation (5 à 15 minutes).")
    ui.info("À la fin, la case en haut à gauche devient VERTE avec « PASS! » (ou ROUGE avec « FAIL! »).")

    result = ui.choose(
        "Que voyez-vous dans Odin ?",
        [("pass", "PASS! (vert) — c'est réussi"), ("fail", "FAIL! (rouge) — échec"), ("wait", "Toujours en cours…")],
    )
    while result == "wait":
        ui.pause("Patientez jusqu'à PASS ou FAIL, puis appuyez sur Entrée.")
        result = ui.choose(
            "Que voyez-vous dans Odin ?",
            [("pass", "PASS! (vert)"), ("fail", "FAIL! (rouge)"), ("wait", "Toujours en cours…")],
        )
    if result == "fail":
        ui.error("Le flash a échoué. Pas de panique : la tablette peut presque toujours être réinstallée.")
        ui.info("Notez le dernier message en bas à gauche d'Odin (zone « Log »), puis :")
        ui.bullet("fermez Odin, remettez la tablette en mode téléchargement,")
        ui.bullet("essayez un autre câble USB / un autre port, et relancez l'assistant.")
        return False
    return True
