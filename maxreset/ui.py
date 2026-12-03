"""Affichage console : titres d'étapes, questions, confirmations, barres de progression.

Tout le texte destiné à l'utilisateur est en français, simple et sans jargon.
"""

from __future__ import annotations

import os
import sys
import time
from typing import Callable, Optional


def _enable_windows_colors() -> bool:
    if os.name != "nt":
        return sys.stdout.isatty()
    try:  # Active les séquences ANSI dans la console Windows 10/11.
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
            return True
    except Exception:
        pass
    return False


_COLORS = _enable_windows_colors() and not os.environ.get("NO_COLOR")


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLORS else text


def bold(t: str) -> str:
    return _c("1", t)


def green(t: str) -> str:
    return _c("92", t)


def yellow(t: str) -> str:
    return _c("93", t)


def red(t: str) -> str:
    return _c("91", t)


def cyan(t: str) -> str:
    return _c("96", t)


def line(char: str = "─", width: int = 70) -> None:
    print(char * width)


def banner(title: str, subtitle: str = "") -> None:
    print()
    line("═")
    print(bold(f"  {title}"))
    if subtitle:
        print(f"  {subtitle}")
    line("═")


def step(number: int, total: int, title: str) -> None:
    print()
    line()
    print(bold(cyan(f"  ÉTAPE {number}/{total} — {title}")))
    line()


def info(msg: str) -> None:
    print(f"  {msg}")


def ok(msg: str) -> None:
    print(green(f"  ✔ {msg}"))


def warn(msg: str) -> None:
    print(yellow(f"  ⚠ {msg}"))


def error(msg: str) -> None:
    print(red(f"  ✖ {msg}"))


def bullet(msg: str) -> None:
    print(f"     • {msg}")


def pause(msg: str = "Appuyez sur Entrée pour continuer…") -> None:
    input(f"\n  ▶ {msg} ")


def ask(
    question: str,
    default: Optional[str] = None,
    validate: Optional[Callable[[str], Optional[str]]] = None,
    transform: Callable[[str], str] = lambda s: s.strip(),
) -> str:
    """Pose une question. `validate` renvoie un message d'erreur, ou None si la réponse est bonne."""
    suffix = f" [{default}]" if default else ""
    while True:
        raw = input(f"\n  ? {question}{suffix} : ")
        value = transform(raw) if raw.strip() else (default or "")
        if not value:
            warn("Merci de répondre (la réponse ne peut pas être vide).")
            continue
        problem = validate(value) if validate else None
        if problem:
            warn(problem)
            continue
        return value


def yes_no(question: str, default: Optional[bool] = None) -> bool:
    hint = {True: "[O/n]", False: "[o/N]", None: "[o/n]"}[default]
    while True:
        raw = input(f"\n  ? {question} {hint} : ").strip().lower()
        if not raw and default is not None:
            return default
        if raw in ("o", "oui", "y", "yes"):
            return True
        if raw in ("n", "non", "no"):
            return False
        warn("Répondez par « o » (oui) ou « n » (non).")


def confirm_word(question: str, word: str) -> bool:
    """Confirmation forte : l'utilisateur doit taper un mot précis (ex. EFFACER)."""
    raw = input(f"\n  ? {question}\n    Tapez {bold(word)} pour confirmer (ou Entrée pour annuler) : ")
    return raw.strip().upper() == word.upper()


def choose(question: str, options: list[tuple[str, str]], default: int = 1) -> str:
    """Menu numéroté. options = [(clé, libellé)]. Renvoie la clé choisie."""
    print(f"\n  ? {question}")
    for i, (_, label) in enumerate(options, 1):
        print(f"     {i}. {label}")
    while True:
        raw = input(f"    Votre choix [{default}] : ").strip()
        idx = default if not raw else (int(raw) if raw.isdigit() else -1)
        if 1 <= idx <= len(options):
            return options[idx - 1][0]
        warn(f"Tapez un numéro entre 1 et {len(options)}.")


class Progress:
    """Barre de progression texte, simple et compatible avec la console Windows."""

    def __init__(self, label: str, total: int, unit: str = "Mo"):
        self.label = label
        self.total = max(total, 1)
        self.unit = unit
        self.done = 0
        self._start = time.monotonic()
        self._last_draw = 0.0

    def advance(self, n: int) -> None:
        self.done += n
        now = time.monotonic()
        if now - self._last_draw >= 0.2 or self.done >= self.total:
            self._last_draw = now
            self._draw()

    def _draw(self) -> None:
        pct = min(self.done / self.total, 1.0)
        width = 30
        filled = int(width * pct)
        bar = "█" * filled + "░" * (width - filled)
        elapsed = max(time.monotonic() - self._start, 0.001)
        speed = self.done / elapsed / 1_000_000
        done_mb = self.done / 1_000_000
        total_mb = self.total / 1_000_000
        sys.stdout.write(
            f"\r  {self.label} [{bar}] {pct*100:5.1f} %  {done_mb:,.0f}/{total_mb:,.0f} {self.unit}  ({speed:.1f} Mo/s)   "
        )
        sys.stdout.flush()

    def set(self, done: int) -> None:
        self.done = done
        self.advance(0)

    def finish(self) -> None:
        self.done = self.total
        self._draw()
        sys.stdout.write("\n")
        sys.stdout.flush()


def wait_until(
    check: Callable[[], bool],
    message: str,
    timeout: Optional[float] = None,
    interval: float = 1.0,
) -> bool:
    """Attend qu'une condition devienne vraie, avec une petite animation. Ctrl+C pour abandonner."""
    spinner = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏" if _COLORS else "|/-\\"
    start = time.monotonic()
    i = 0
    try:
        while True:
            if check():
                sys.stdout.write("\r" + " " * 78 + "\r")
                return True
            if timeout is not None and time.monotonic() - start > timeout:
                sys.stdout.write("\n")
                return False
            sys.stdout.write(f"\r  {spinner[i % len(spinner)]} {message}")
            sys.stdout.flush()
            i += 1
            time.sleep(interval)
    except KeyboardInterrupt:
        sys.stdout.write("\n")
        return False
