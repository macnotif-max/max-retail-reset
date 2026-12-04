"""Assistant étape par étape : réinitialiser une tablette Samsung de démonstration."""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import shutil
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Optional

from maxreset import __version__, admin, device, drivers, journal, package, paths, selfinstall, ui
from maxreset.flasher import odin
from maxreset.fus.client import FusClient, FusError, fetch_latest_version
from maxreset.fus import firmware as fw

TOTAL = 10
DEFAULT_REGION = "XEF"
REGIONS = [
    ("XEF", "XEF — France (recommandé)"),
    ("EUX", "EUX — Europe"),
    ("BTU", "BTU — Royaume-Uni"),
    ("DBT", "DBT — Allemagne"),
    ("autre", "Autre code (saisie manuelle)"),
]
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
    ui.step(2, TOTAL, "Brancher la tablette")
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
    ui.step(3, TOTAL, "Mettre la tablette en mode téléchargement")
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


def identify(dev: device.UsbDevice, simulation: bool) -> tuple[str, str, Optional[device.DeviceInfo]]:
    ui.step(4, TOTAL, "Identifier la tablette (numéro de série et modèle)")
    info: Optional[device.DeviceInfo] = None
    if simulation:
        info = device.DeviceInfo(raw={"MODEL": "SM-X230", "FWVER": "X230XXU1AYA1", "SALES": "XEF"})
    elif dev.port:
        ui.info("Lecture des informations de la tablette (lecture seule, rien n'est modifié)…")
        info = device.read_device_info(dev.port)
    if info and info.raw:
        log.info("DVIF: %s", info.raw)
        ui.ok("Informations lues automatiquement :")
        if info.model:
            ui.bullet(f"Modèle : {info.model}")
        if info.firmware:
            ui.bullet(f"Firmware actuel : {info.firmware}")
        if info.sales_code:
            ui.bullet(f"Région actuelle (CSC) : {info.sales_code}")
    else:
        ui.info("Lecture automatique impossible : on va saisir les informations à la main.")

    ui.info("")
    ui.info("Le numéro de série est demandé par Samsung pour autoriser le téléchargement du firmware.")
    ui.info("Où le trouver : sur la boîte, sur l'étiquette au dos / sous la tablette, ou dans")
    ui.info("Paramètres > À propos de la tablette > Numéro de série (11 caractères, ex. R9XXXXXXXXX).")
    default_serial = info.serial if info and info.serial and not device.serial_problem(info.serial) else None
    serial = ui.ask(
        "Numéro de série", default=default_serial, validate=device.serial_problem, transform=device.normalize_serial
    )

    ui.step(5, TOTAL, "Modèle de la tablette")
    ui.info("Exemples : SM-X230 (Tab A11+), SM-X130 (Tab A11), SM-X520 (Tab S10 FE).")
    detected = info.model if info else None
    model = ui.ask("Nom du modèle", default=detected, validate=device.model_problem, transform=device.normalize_model)
    if detected and model != detected:
        ui.error(f"Le modèle saisi ({model}) est différent du modèle lu sur la tablette ({detected}).")
        ui.error("Par sécurité, on n'installe jamais le firmware d'un autre modèle.")
        raise Abort("ECHEC", f"Modèle saisi {model} ≠ modèle détecté {detected}")
    if not detected and not ui.yes_no(f"Confirmez-vous que la tablette est bien un {model} ?", default=True):
        raise Abort("ABANDON", "Modèle non confirmé")
    return serial, model, info


def choose_region() -> str:
    ui.step(6, TOTAL, "Région du système (CSC)")
    ui.info("La région « XEF » (France, non bridée) est celle des tablettes vendues en France.")
    choice = ui.choose("Quelle région installer ?", REGIONS, default=1)
    if choice == "autre":
        choice = ui.ask(
            "Code région (3 lettres)",
            transform=lambda s: s.strip().upper(),
            validate=lambda s: None if len(s) == 3 and s.isalpha() else "Le code fait 3 lettres (ex. XEF).",
        )
    return choice


def free_space_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / 1e9


def obtain_firmware(model: str, region: str, serial: str, current_fw: Optional[str], simulation: bool):
    ui.step(7, TOTAL, "Téléchargement du firmware officiel Samsung")
    if simulation:
        return _fake_firmware(model, region)

    ui.info(f"Recherche de la dernière version officielle pour {model} / {region}…")
    try:
        latest = fetch_latest_version(model, region)
        ui.ok(f"Dernière version Samsung : {latest.split('/')[0]}")
        client = FusClient()
        info = fw.get_firmware_info(client, model, region, latest, serial)
    except FusError as e:
        ui.error(str(e))
        raise Abort("ECHEC", str(e))
    log.info("Firmware: %s (%s octets) path=%s", info.filename, info.size, info.remote_path)

    package.check_no_downgrade(current_fw, info.version)

    workdir = paths.firmware_dir() / f"{model}_{region}_{info.ap_version}"
    workdir.mkdir(parents=True, exist_ok=True)
    marker = workdir / "VERIFIE.ok"
    extracted_dir = workdir / "fichiers"

    if marker.exists():
        ui.ok("Ce firmware a déjà été téléchargé et vérifié pour une tablette précédente : on le réutilise.")
    else:
        need = info.size * 2.3 / 1e9
        free = free_space_gb(workdir)
        if free < need:
            msg = f"Pas assez d'espace disque : il faut environ {need:.0f} Go libres, il reste {free:.0f} Go."
            ui.error(msg)
            raise Abort("ECHEC", msg)

        enc = workdir / info.filename
        zip_path = workdir / info.decrypted_name
        if not zip_path.exists():
            ui.info(f"Taille : {info.size/1e9:.1f} Go. Cela peut prendre de 10 minutes à plus d'une heure.")
            ui.info("Si la connexion coupe, relancez simplement l'assistant : le téléchargement reprendra.")
            bar = ui.Progress("Téléchargement ", info.size)
            try:
                fw.download(client, info, enc, on_position=bar.set)
            except FusError as e:
                print()
                ui.error(str(e))
                raise Abort("ECHEC", str(e))
            bar.finish()

            bar = ui.Progress("Contrôle       ", info.size)
            try:
                fw.verify_encrypted(info, enc, bar.advance)
            except FusError as e:
                print()
                ui.error(str(e))
                raise Abort("ECHEC", str(e))
            bar.finish()
            ui.ok("Fichier intact (contrôle CRC Samsung OK).")

            bar = ui.Progress("Déchiffrement  ", info.size)
            fw.decrypt(info, enc, zip_path, bar.advance)
            bar.finish()
            enc.unlink(missing_ok=True)

        _unpack_and_verify(zip_path, extracted_dir)
        marker.write_text(f"{info.filename}\n{info.version}\n", encoding="utf-8")
        zip_path.unlink(missing_ok=True)  # On garde uniquement les fichiers prêts à flasher.

    files = package.select_files(sorted(extracted_dir.glob("*.tar.md5")))
    package.check_matches_model(files, model, info.filename)
    ui.ok("Le firmware correspond bien au modèle de la tablette.")
    for label, p in files.as_list():
        ui.bullet(f"{label} : {p.name}")
    if files.cp is None:
        ui.info("   (Pas de fichier CP : normal pour une tablette Wi-Fi.)")
    return files, info.ap_version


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
    ui.step(8, TOTAL, "Confirmation finale")
    ui.warn("TOUT sera effacé sur la tablette (applications, photos, réglages, mode démo).")
    ui.info(f"Tablette : {model}   N° de série : {serial}")
    ui.info(f"Système qui sera installé : {version} (officiel Samsung)")
    if not ui.confirm_word("Voulez-vous vraiment effacer et réinstaller cette tablette ?", "EFFACER"):
        ui.info("Annulé. Rien n'a été modifié sur la tablette.")
        raise Abort("ABANDON", "Confirmation finale refusée")


def flash(files: package.FlashFiles, simulation: bool) -> None:
    ui.step(9, TOTAL, "Installation du firmware (flash)")
    if simulation:
        ui.ok("[Simulation] Arrêt avant le flash : aucune tablette n'a été modifiée.")
        raise Abort("ABANDON", "Simulation terminée")
    if not odin.guided_flash(files):
        raise Abort("ECHEC", "Flash non réussi (Odin)")
    ui.ok("Installation réussie (PASS) !")


def after_reboot() -> str:
    ui.step(10, TOTAL, "Redémarrage et vérification")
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
        connect_usb()
        dev = download_mode(simulation)
        serial, model, info = identify(dev, simulation)
        entry.numero_serie, entry.modele = serial, model
        entry.firmware_avant = (info.firmware if info else "") or ""
        region = choose_region()
        entry.region_csc = region
        files, version = obtain_firmware(model, region, serial, entry.firmware_avant or None, simulation)
        entry.firmware_installe = version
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
