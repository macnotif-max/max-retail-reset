"""Assistant étape par étape : réinitialiser une tablette Samsung de démonstration."""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import re
import shutil
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Optional

from maxreset import __version__, admin, device, drivers, journal, package, paths, selfinstall, ui
from maxreset.flasher import odin

TOTAL = 8
KIOSK_URL_HINT = "QR code du module kiosque (projet Max Retail Demo)"

log = logging.getLogger("maxreset")


class Abort(Exception):
    """Arrêt volontaire et propre de l'assistant (avec message déjà affiché)."""

    def __init__(self, result: str = "ABANDON", note: str = ""):
        super().__init__(note)
        self.result = result
        self.note = note


def setup_logging() -> Path:
    path = paths.logs_dir() / f"session_{datetime.now():%Y%m%d_%H%M%S}.log"
    logging.basicConfig(
        filename=path,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )
    log.info("Max Retail Reset %s démarré", __version__)
    return path


# ─────────────────────────────── Étapes ───────────────────────────────


def welcome() -> None:
    print()
    ui.info("Cet assistant réinstalle le système officiel Samsung (grand public) sur la tablette,")
    ui.info("ce qui supprime définitivement le « mode démo » (Retail Mode).")
    print()
    ui.warn("À utiliser UNIQUEMENT sur des tablettes qui appartiennent au magasin.")
    ui.warn("TOUT le contenu de la tablette sera effacé.")
    ui.warn("Batterie chargée à 50 % minimum. Ne débranchez rien pendant l'opération.")
    ui.warn("Le PC doit rester allumé et connecté à Internet (téléchargement de plusieurs Go).")
    ui.pause("Appuyez sur Entrée pour commencer (ou fermez la fenêtre pour quitter).")


def check_ownership_and_enrollment(simulation: bool) -> None:
    ui.step(1, TOTAL, "Vérifications avant de commencer")
    if not ui.yes_no("Cette tablette a-t-elle été ACHETÉE par le magasin (elle n'est pas prêtée par Samsung) ?"):
        ui.error("Une tablette prêtée par Samsung ne doit pas être réinitialisée : elle appartient à Samsung.")
        ui.info("Contactez votre interlocuteur Samsung pour la faire libérer.")
        raise Abort("BLOQUE_SAMSUNG", "Tablette déclarée non achetée")

    ui.info("Quand la tablette est allumée, regardez l'écran du mode démo.")
    ui.info("Voyez-vous un écran BLEU « Retail Mode Platform » qui affiche « Server Status » en VERT")
    ui.info("et une « Kinesis Key » ?")
    if ui.yes_no("Voyez-vous cet écran (Server Status vert / Kinesis Key) ?", default=False):
        explain_samsung_enrolled()
        raise Abort("BLOQUE_SAMSUNG", "Écran Retail Mode Platform / Kinesis détecté")
    ui.ok("Pas de signe d'enrôlement Samsung visible.")

    if not simulation and os.name == "nt":
        if drivers.is_installed():
            ui.ok("Pilote USB Samsung présent sur ce PC.")
        else:
            ui.warn("Le pilote USB Samsung n'est pas installé sur ce PC. Sans lui, Windows ne verra pas la tablette.")
            ui.info("J'ouvre la page officielle Samsung : téléchargez « Samsung Android USB Driver for Windows »,")
            ui.info("lancez le fichier et cliquez sur Suivant jusqu'à la fin.")
            drivers.open_download_page()
            ui.pause("Quand le pilote est installé, appuyez sur Entrée.")
            if not drivers.is_installed():
                ui.warn("Je ne détecte toujours pas le pilote. On continue quand même ; si la tablette n'est pas")
                ui.warn("détectée à l'étape suivante, redémarrez le PC puis relancez l'assistant.")


def explain_samsung_enrolled() -> None:
    ui.error("Cette tablette semble ENRÔLÉE chez Samsung (gérée à distance par Samsung).")
    ui.info("Dans ce cas, réinstaller le système NE SUFFIT PAS : le mode démo revient tout seul dès que la")
    ui.info("tablette se connecte au Wi-Fi. Seul Samsung peut la libérer (demande via votre contact Samsung,")
    ui.info("avec le numéro de série). L'assistant s'arrête ici pour ne pas vous faire perdre de temps.")


def connect_usb() -> None:
    ui.step(4, TOTAL, "Brancher la tablette")
    ui.info("Branchez la tablette au PC avec le câble USB.")
    ui.bullet("Utilisez de préférence le câble d'origine Samsung (certains câbles ne font que charger).")
    ui.bullet("Sur un PC fixe, utilisez un port USB à l'ARRIÈRE (directement sur la carte mère).")
    ui.bullet("Évitez les hubs / multiprises USB.")
    ui.pause("Câble branché au PC ? Appuyez sur Entrée.")


DOWNLOAD_MODE_HELP = [
    "1. ÉTEIGNEZ la tablette complètement.",
    "   (Si le mode démo empêche de l'éteindre : maintenez Volume BAS + bouton latéral ~10 secondes ;",
    "    dès que l'écran devient noir, passez tout de suite au point 2.)",
    "2. Débranchez le câble CÔTÉ TABLETTE (il reste branché au PC).",
    "3. Maintenez Volume HAUT + Volume BAS en même temps, et sans relâcher,",
    "   rebranchez le câble USB dans la tablette.",
    "4. Un écran d'avertissement bleu/vert apparaît : relâchez, puis appuyez UNE FOIS sur Volume HAUT.",
    "5. L'écran affiche « Downloading… Do not turn off target » : c'est le mode téléchargement.",
    "",
    "⚠ Vous voyez un menu noir avec « Reboot system now / Wipe cache… / Power off » ?",
    "  Ce n'est PAS le bon mode (c'est le mode « Recovery », obtenu avec le bouton latéral).",
    "  → Appuyez sur Volume BAS jusqu'à « Power off », puis sur le bouton latéral pour valider.",
    "  → Attendez 10 secondes (écran noir), puis recommencez au point 3",
    "    (SANS toucher au bouton latéral : uniquement Volume HAUT + Volume BAS + câble).",
]


def download_mode(simulation: bool) -> device.UsbDevice:
    ui.step(5, TOTAL, "Mettre la tablette en mode téléchargement")
    ui.info("Cette étape se fait à la main : aucun logiciel ne peut appuyer sur les boutons à votre place")
    ui.info("(c'est une sécurité de Samsung).")
    print()
    for l in DOWNLOAD_MODE_HELP:
        ui.info(l)
    print()
    ui.info("J'attends que le PC détecte la tablette… (Ctrl+C pour abandonner)")

    if simulation:
        time.sleep(1.5)
        dev = device.UsbDevice(pid=device.DOWNLOAD_MODE_PID, name="SIMULATION", port="COM99")
    else:
        found: list[device.UsbDevice] = []
        warned_normal = [False]

        def check() -> bool:
            d = device.find_download_mode()
            if d:
                found.append(d)
                return True
            if not warned_normal[0] and device.is_connected_normal_mode():
                warned_normal[0] = True
                print()
                ui.warn("La tablette est branchée mais ALLUMÉE normalement, pas en mode téléchargement.")
                ui.warn("Reprenez les points 1 à 4 ci-dessus.")
            return False

        while not ui.wait_until(check, "En attente de la tablette en mode téléchargement…", timeout=600):
            ui.warn("Toujours rien après plusieurs minutes.")
            ui.bullet("Vérifiez l'écran : il doit afficher « Downloading… ».")
            ui.bullet("Essayez un autre câble ou un autre port USB.")
            ui.bullet("Vérifiez que le pilote USB Samsung est installé (redémarrez le PC si besoin).")
            if not ui.yes_no("Voulez-vous continuer à attendre ?", default=True):
                raise Abort("ABANDON", "Tablette jamais détectée en mode téléchargement")
        dev = found[0]
    ui.ok(f"Tablette détectée en mode téléchargement ({dev.port or dev.name}).")

    ui.info("")
    ui.info("Regardez l'écran de la tablette : en haut à gauche, il y a des petites lignes de texte.")
    ui.info("Cherchez la ligne « KG STATE » (ou « KG Status »).")
    kg = ui.choose(
        "Que vaut « KG STATE » ?",
        [
            ("ok", "Checking / Completed / Prenormal, ou la ligne n'existe pas"),
            ("locked", "Active / Locked"),
            ("unsure", "Je n'arrive pas à lire"),
        ],
    )
    if kg == "locked":
        ui.error("« KG STATE : Active/Locked » = la tablette est verrouillée à distance (Knox Guard).")
        explain_samsung_enrolled()
        raise Abort("BLOQUE_SAMSUNG", "KG STATE Active/Locked")
    if kg == "unsure":
        ui.warn("D'accord, on continue. On vérifiera après le redémarrage.")
    return dev


def identify() -> tuple[str, str]:
    ui.step(2, TOTAL, "Identifier la tablette (numéro de série et modèle)")
    ui.info("Le numéro de série sert au journal : une ligne par tablette traitée.")
    ui.info("Où le trouver : sur la boîte, sur l'étiquette au dos / sous la tablette, ou dans")
    ui.info("Paramètres > À propos de la tablette > Numéro de série (11 caractères, ex. R9XXXXXXXXX).")
    serial = ui.ask("Numéro de série", validate=device.serial_problem, transform=device.normalize_serial)
    ui.info("")
    ui.info("Modèle : écrit sur la boîte, au dos, ou sur l'écran du mode téléchargement (« PRODUCT NAME »).")
    ui.info("Exemples : SM-X230 (Tab A11+), SM-X130 (Tab A11), SM-X520 (Tab S10 FE).")
    model = ui.ask("Nom du modèle", validate=device.model_problem, transform=device.normalize_model)
    return serial, model


def free_space_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / 1e9


def incoming_dir() -> Path:
    d = paths.firmware_dir() / "A_INSTALLER"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _ap_version(flash_files: package.FlashFiles) -> str:
    """AP_X230XXU1AYJB_X230XXU1AYJB_MQB…tar.md5 → X230XXU1AYJB"""
    parts = flash_files.ap.name.split("_")
    return parts[1] if len(parts) > 1 else flash_files.ap.name


def region_from_name(name: str) -> str:
    for code in ("XEF", "OXM", "EUX", "XEO", "DBT", "BTU", "ITV", "PHE"):
        if re.search(rf"(^|[_\-.]){code}([_\-.]|$)", name.upper()):
            return code
    return ""


def _candidate_sources(model: str) -> list[Path]:
    code = package.model_code(model)
    inbox = incoming_dir()
    zips = [p for p in inbox.glob("*.zip") if code in p.name.upper()]
    loose = [p for p in inbox.glob("*.tar.md5") if f"_{code}" in p.name.upper()]
    others = [p for p in inbox.glob("*.zip") if code not in p.name.upper()]
    if others:
        ui.warn("Fichiers ignorés (pas pour ce modèle) : " + ", ".join(p.name for p in others))
    out = sorted(zips, key=lambda p: p.name, reverse=True)
    if loose:
        out.append(inbox)  # fichiers BL/AP/CSC posés directement dans le dossier
    return out


def obtain_firmware(model: str, simulation: bool) -> tuple[package.FlashFiles, str, str]:
    ui.step(3, TOTAL, "Fichier du système officiel Samsung (firmware)")
    if simulation:
        files, ver = _fake_firmware(model, "XEF")
        return files, ver, "XEF"

    code = package.model_code(model)
    inbox = incoming_dir()
    ui.info("Le téléchargement automatique depuis Samsung est en cours de reconstruction")
    ui.info("(Samsung a changé son système). En attendant, déposez le fichier firmware")
    ui.info("dans le dossier qui va s'ouvrir :")
    ui.info("")
    ui.bullet(f"Le fichier doit être pour le modèle {model} (son nom contient « {code} »).")
    ui.bullet("Version française : région XEF (ou firmware européen « OXM », qui contient la France).")
    ui.bullet("Prenez la version la PLUS RÉCENTE disponible (dernier Android).")
    ui.bullet("Format : le fichier .zip tel quel, ou les fichiers BL_, AP_, CSC_ (.tar.md5).")
    ui.bullet("Le logiciel vérifie tout avant d'installer : un mauvais fichier sera refusé.")
    ui.info(f"Dossier : {inbox}")
    if os.name == "nt":
        os.startfile(inbox)  # type: ignore[attr-defined]

    while True:
        ui.pause("Quand le fichier est dans le dossier (copie terminée), appuyez sur Entrée.")
        sources = _candidate_sources(model)
        if sources:
            break
        ui.warn(f"Aucun fichier pour {model} trouvé dans le dossier.")
        if not ui.yes_no("Réessayer ? (« n » pour abandonner)", default=True):
            raise Abort("ABANDON", "Pas de fichier firmware fourni")

    source = sources[0]
    if len(sources) > 1:
        key = ui.choose(
            "Plusieurs firmwares trouvés. Lequel installer ?",
            [(str(i), p.name if p != inbox else "Fichiers .tar.md5 posés dans le dossier") for i, p in enumerate(sources)],
        )
        source = sources[int(key)]
    ui.ok(f"Fichier choisi : {source.name}")

    if source.suffix.lower() == ".zip":
        need = source.stat().st_size * 1.2 / 1e9
        free = free_space_gb(inbox)
        if free < need:
            msg = f"Pas assez d'espace disque : il faut environ {need:.0f} Go libres, il reste {free:.0f} Go."
            ui.error(msg)
            raise Abort("ECHEC", msg)
        workdir = inbox / source.stem
        marker = workdir / "VERIFIE.ok"
        if marker.exists():
            ui.ok("Ce firmware a déjà été vérifié pour une tablette précédente : on le réutilise.")
        else:
            _unpack_and_verify(source, workdir)
            marker.write_text(source.name, encoding="utf-8")
        tars = sorted(workdir.glob("*.tar.md5"))
        label = source.name
    else:
        tars = sorted(p for p in inbox.glob("*.tar.md5") if f"_{code}" in p.name.upper())
        bar = ui.Progress("Vérification   ", sum(p.stat().st_size for p in tars))
        for p in tars:
            package.verify_tar_md5(p, bar.advance)
        bar.finish()
        ui.ok("Intégrité de tous les fichiers vérifiée (MD5).")
        label = model

    files = package.select_files(tars)
    package.check_matches_model(files, model, label)
    version = _ap_version(files)
    region = region_from_name(label) or region_from_name(files.csc.name)
    ui.ok(f"Le firmware correspond bien au modèle {model}.")
    ui.info(f"Version du système : {ui.bold(version)}" + (f"   Région : {region}" if region else ""))
    for lbl, p in files.as_list():
        ui.bullet(f"{lbl} : {p.name}")
    if files.cp is None:
        ui.info("   (Pas de fichier CP : normal pour une tablette Wi-Fi.)")
    if region and region not in ("XEF", "OXM", "EUX"):
        ui.warn(f"Attention : région {region}, ce n'est pas la version française (XEF).")
        if not ui.yes_no("Continuer quand même ?", default=False):
            raise Abort("ABANDON", f"Région {region} refusée")
    return files, version, region


def read_tablet_info(dev: device.UsbDevice, model: str, new_version: str, simulation: bool) -> Optional[device.DeviceInfo]:
    """Contrôles de sécurité : la tablette branchée doit être du bon modèle."""
    info: Optional[device.DeviceInfo] = None
    if simulation:
        info = device.DeviceInfo(raw={"MODEL": model, "FWVER": f"{package.model_code(model)}XXU1AYA1"})
    elif dev.port:
        info = device.read_device_info(dev.port)
    if info and info.raw:
        log.info("DVIF: %s", info.raw)
        if info.model and info.model != model:
            ui.error(f"La tablette branchée est un {info.model}, pas un {model}. Arrêt par sécurité.")
            raise Abort("ECHEC", f"Modèle branché {info.model} ≠ {model}")
        package.check_no_downgrade(info.firmware, new_version)
    ui.info("")
    ui.info("Vérifiez sur l'écran bleu de la tablette la ligne « PRODUCT NAME ».")
    if not ui.yes_no(f"La tablette affiche bien « PRODUCT NAME : {model} » ?", default=True):
        ui.error("Le firmware préparé n'est pas pour cette tablette. Arrêt par sécurité, rien n'a été modifié.")
        raise Abort("ECHEC", "PRODUCT NAME différent du modèle saisi")
    return info


def _unpack_and_verify(zip_path: Path, out_dir: Path) -> None:
    size = zip_path.stat().st_size
    bar = ui.Progress("Extraction     ", size)
    try:
        files = package.extract(zip_path, out_dir, bar.advance)
    except package.PackageError as e:
        print()
        ui.error(str(e))
        raise Abort("ECHEC", str(e))
    bar.finish()
    tars = [p for p in files if p.name.lower().endswith(".tar.md5")]
    total = sum(p.stat().st_size for p in tars)
    bar = ui.Progress("Vérification   ", total)
    try:
        for p in tars:
            package.verify_tar_md5(p, bar.advance)
    except package.PackageError as e:
        print()
        ui.error(str(e))
        shutil.rmtree(out_dir, ignore_errors=True)
        raise Abort("ECHEC", str(e))
    bar.finish()
    ui.ok("Intégrité de tous les fichiers vérifiée (MD5).")


def _fake_firmware(model: str, region: str):
    """Mode simulation : faux fichiers minuscules, aucun accès réseau."""
    import io
    import tarfile

    ver = f"{package.model_code(model)}XXU1AYB2"
    d = paths.firmware_dir() / f"SIMULATION_{model}_{region}"
    d.mkdir(parents=True, exist_ok=True)
    for prefix in ("BL", "AP", "CSC", "HOME_CSC"):
        p = d / f"{prefix}_{ver}_{ver}_MQB000_REV00_user_low_ship.tar.md5"
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as t:
            data = b"simulation"
            ti = tarfile.TarInfo("dummy.img")
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))
        raw = buf.getvalue()
        p.write_bytes(raw + f"{hashlib.md5(raw).hexdigest()}  {p.name[:-4]}\n".encode())
        package.verify_tar_md5(p)
    files = package.select_files(sorted(d.glob("*.tar.md5")))
    package.check_matches_model(files, model, f"{model}_SIMULATION.zip")
    ui.ok("[Simulation] Faux firmware préparé et vérifié.")
    return files, ver


def final_confirmation(model: str, serial: str, version: str) -> None:
    ui.step(6, TOTAL, "Confirmation finale")
    ui.warn("TOUT sera effacé sur la tablette (applications, photos, réglages, mode démo).")
    ui.info(f"Tablette : {model}   N° de série : {serial}")
    ui.info(f"Système qui sera installé : {version} (officiel Samsung)")
    if not ui.confirm_word("Voulez-vous vraiment effacer et réinstaller cette tablette ?", "EFFACER"):
        ui.info("Annulé. Rien n'a été modifié sur la tablette.")
        raise Abort("ABANDON", "Confirmation finale refusée")


def flash(files: package.FlashFiles, simulation: bool) -> None:
    ui.step(7, TOTAL, "Installation du firmware (flash)")
    if simulation:
        ui.ok("[Simulation] Arrêt avant le flash : aucune tablette n'a été modifiée.")
        raise Abort("ABANDON", "Simulation terminée")
    if not odin.guided_flash(files):
        raise Abort("ECHEC", "Flash non réussi (Odin)")
    ui.ok("Installation réussie (PASS) !")


def after_reboot() -> str:
    ui.step(8, TOTAL, "Redémarrage et vérification")
    ui.info("La tablette redémarre toute seule (le premier démarrage peut prendre 5 minutes).")
    ui.warn("NE CONNECTEZ PAS la tablette au Wi-Fi pour l'instant.")
    ui.pause("Quand un écran s'affiche sur la tablette, appuyez sur Entrée.")
    screen = ui.choose(
        "Que voyez-vous sur la tablette ?",
        [
            ("welcome", "L'écran de bienvenue normal (« Bienvenue », choix de la langue)"),
            ("retail", "Encore un écran « Retail Mode » / mode démo / demande de code"),
            ("other", "Autre chose / la tablette reste bloquée sur le logo"),
        ],
    )
    if screen == "welcome":
        ui.ok("Le mode démo a disparu : la tablette est comme neuve.")
        return "non"
    if screen == "retail":
        ui.error("Le mode démo est revenu malgré la réinstallation.")
        explain_samsung_enrolled()
        return "oui"
    ui.warn("Si la tablette reste plus de 15 minutes sur le logo : maintenez Volume BAS + bouton latéral")
    ui.warn("10 secondes pour la redémarrer. Si le problème persiste, relancez l'assistant depuis le début.")
    return "inconnu"


def handover() -> None:
    print()
    ui.banner("C'EST TERMINÉ — SUITE : installer le module kiosque")
    ui.info("Sur l'écran de bienvenue de la tablette :")
    ui.bullet("NE vous connectez PAS au Wi-Fi.")
    ui.bullet("Tapez 6 fois rapidement au même endroit sur l'écran de bienvenue.")
    ui.bullet("L'appareil photo s'ouvre (« lecteur de QR code ») : scannez le " + KIOSK_URL_HINT + ".")
    ui.info("La suite se fait automatiquement sur la tablette.")


# ─────────────────────────────── Programme ───────────────────────────────


def run(simulation: bool) -> int:
    entry = journal.Entry(version_outil=__version__)
    try:
        welcome()
        check_ownership_and_enrollment(simulation)
        serial, model = identify()
        entry.numero_serie, entry.modele = serial, model
        files, version, region = obtain_firmware(model, simulation)
        entry.firmware_installe, entry.region_csc = version, region
        connect_usb()
        dev = download_mode(simulation)
        info = read_tablet_info(dev, model, version, simulation)
        entry.firmware_avant = (info.firmware if info else "") or ""
        final_confirmation(model, serial, version)
        flash(files, simulation)
        entry.resultat = "SUCCES"
        entry.retail_mode_revenu = after_reboot()
        if entry.retail_mode_revenu == "oui":
            entry.resultat = "BLOQUE_SAMSUNG"
        else:
            handover()
        return 0
    except Abort as a:
        entry.resultat = a.result
        entry.remarque = a.note
        log.info("Arrêt: %s %s", a.result, a.note)
        return 1
    except package.PackageError as e:
        ui.error(str(e))
        entry.resultat, entry.remarque = "ECHEC", str(e)
        return 1
    except KeyboardInterrupt:
        print()
        ui.warn("Assistant interrompu.")
        entry.remarque = "Interrompu (Ctrl+C)"
        return 1
    finally:
        if entry.numero_serie or entry.resultat != "ABANDON" or entry.remarque:
            try:
                p = journal.append(entry)
                ui.info(f"Journal mis à jour : {p}")
            except OSError as e:
                ui.warn(f"Impossible d'écrire le journal : {e}")


def open_journal() -> None:
    p = journal.journal_path()
    if not p.exists():
        ui.info("Aucune tablette dans le journal pour l'instant.")
        return
    ui.info(f"Journal : {p}")
    if os.name == "nt":
        os.startfile(p)  # type: ignore[attr-defined]
        ui.ok("Le journal s'ouvre (Excel ou Bloc-notes).")


def home_menu() -> int:
    """Menu d'accueil : on y revient après chaque tablette."""
    code = 0
    session = admin.Session()
    if not admin.is_configured():
        admin.setup(first_time=True)
        session.unlocked = True
    while True:
        ui.banner(f"MAX RETAIL RESET  v{__version__}", "Réinitialisation des tablettes Samsung de démonstration")
        lock = "" if session.unlocked else "  🔒 admin"
        choice = ui.choose(
            "Que voulez-vous faire ?",
            [
                ("reset", f"Réinitialiser une tablette{lock}"),
                ("update", f"Mettre à jour le logiciel{lock}"),
                ("journal", "Voir le journal des tablettes"),
                ("simu", "Essai sans tablette (simulation)"),
                ("code", f"Changer le code administrateur{lock}"),
                ("quit", "Quitter"),
            ],
        )
        if choice == "quit":
            return code
        if choice == "reset":
            if session.require("Réinitialiser une tablette"):
                code = run(simulation=False)
        elif choice == "update":
            if session.require("Mettre à jour le logiciel"):
                selfinstall.check_for_update(manual=True)
        elif choice == "code":
            if session.require("Changer le code administrateur"):
                admin.setup(first_time=False)
        elif choice == "journal":
            open_journal()
        else:
            code = run(simulation=True)
        ui.pause("Appuyez sur Entrée pour revenir au menu.")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="MaxRetailReset", description="Réinitialisation des tablettes Samsung de démo")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--simulation", action="store_true", help="Parcourir l'assistant sans tablette ni téléchargement")
    parser.add_argument("--journal", action="store_true", help="Ouvrir le journal des tablettes")
    args = parser.parse_args(argv)

    if args.journal:
        open_journal()
        return 0

    log_path = setup_logging()
    try:
        selfinstall.ensure_installed()
        selfinstall.check_for_update(manual=False)
        if args.simulation:
            return run(simulation=True)
        return home_menu()
    except (KeyboardInterrupt, EOFError):
        return 1
    except Exception:
        log.error("Erreur inattendue:\n%s", traceback.format_exc())
        ui.error("Erreur inattendue. Rien d'autre n'a été modifié.")
        ui.info(f"Détails techniques enregistrés ici : {log_path}")
        if getattr(sys, "frozen", False) or os.name == "nt":
            ui.pause("Appuyez sur Entrée pour fermer.")
        return 2
