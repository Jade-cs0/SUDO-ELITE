"""
ui.py — Fonctions d'affichage communes à tous les modules.

On reste volontairement en bibliothèque standard : les couleurs sont des
séquences ANSI simples, désactivées automatiquement si la sortie n'est pas
un terminal (redirection vers un fichier) ou si NO_COLOR est défini.
"""

import os
import sys
import unicodedata

# --------------------------------------------------------------------------
# Couleurs ANSI
# --------------------------------------------------------------------------
_COLOR_ENABLED = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def set_color(enabled: bool) -> None:
    """Active / désactive les couleurs (option --no-color du menu)."""
    global _COLOR_ENABLED
    _COLOR_ENABLED = enabled


def _c(code: str, text: str) -> str:
    """Entoure `text` d'un code couleur ANSI si les couleurs sont actives."""
    if not _COLOR_ENABLED:
        return text
    return f"\033[{code}m{text}\033[0m"


def bold(t: str) -> str:
    return _c("1", t)


def red(t: str) -> str:
    return _c("31", t)


def green(t: str) -> str:
    return _c("32", t)


def yellow(t: str) -> str:
    return _c("33", t)


def blue(t: str) -> str:
    return _c("34", t)


def magenta(t: str) -> str:
    return _c("35", t)


def cyan(t: str) -> str:
    return _c("36", t)


def dim(t: str) -> str:
    return _c("2", t)


# Palette utilisée pour colorer les processus dans le diagramme de Gantt
_PALETTE = ["41", "42", "43", "44", "45", "46", "101", "102", "103", "104", "105", "106"]


def bg_for(index: int, text: str) -> str:
    """Fond coloré différent pour chaque processus (index = rang du processus)."""
    return _c(_PALETTE[index % len(_PALETTE)] + ";30", text)


# --------------------------------------------------------------------------
# Largeur visible d'une chaîne (sans les codes ANSI, accents compris)
# --------------------------------------------------------------------------
def visible_len(s: str) -> int:
    """Longueur affichée d'une chaîne en ignorant les séquences ANSI."""
    n, i = 0, 0
    while i < len(s):
        if s[i] == "\033":
            # saute la séquence ESC [ ... m
            while i < len(s) and s[i] != "m":
                i += 1
            i += 1
            continue
        if unicodedata.combining(s[i]) == 0:
            n += 1
        i += 1
    return n


def pad(s: str, width: int, align: str = "<") -> str:
    """Complète `s` avec des espaces jusqu'à `width` caractères visibles."""
    gap = max(0, width - visible_len(s))
    if align == ">":
        return " " * gap + s
    if align == "^":
        left = gap // 2
        return " " * left + s + " " * (gap - left)
    return s + " " * gap


# --------------------------------------------------------------------------
# Tableaux et titres
# --------------------------------------------------------------------------
def table(headers, rows, aligns=None) -> str:
    """
    Construit un tableau texte encadré.

    headers : liste des titres de colonnes
    rows    : liste de lignes (chaque ligne = liste de valeurs)
    aligns  : liste de '<', '>' ou '^' (par défaut : texte à gauche, nombres à droite)
    """
    rows = [[str(v) for v in r] for r in rows]
    ncol = len(headers)
    if aligns is None:
        aligns = []
        for j in range(ncol):
            col = [r[j] for r in rows if j < len(r)]
            numeric = col and all(_is_number(v) for v in col)
            aligns.append(">" if numeric else "<")
    widths = [visible_len(h) for h in headers]
    for r in rows:
        for j, v in enumerate(r):
            widths[j] = max(widths[j], visible_len(v))

    sep = "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    out = [sep]
    out.append("| " + " | ".join(pad(bold(h), widths[j], "^") for j, h in enumerate(headers)) + " |")
    out.append(sep.replace("-", "="))
    for r in rows:
        out.append("| " + " | ".join(pad(v, widths[j], aligns[j]) for j, v in enumerate(r)) + " |")
    out.append(sep)
    return "\n".join(out)


def _is_number(v: str) -> bool:
    try:
        float(v.replace(",", "."))
        return True
    except ValueError:
        return False


def title(text: str) -> str:
    """Titre de section encadré."""
    line = "═" * (visible_len(text) + 4)
    return f"\n{cyan(line)}\n{cyan('║')} {bold(text)} {cyan('║')}\n{cyan(line)}"


def subtitle(text: str) -> str:
    return f"\n{bold(yellow('▸ ' + text))}"


def fmt(x: float, nd: int = 2) -> str:
    """Formate un nombre : entier si possible, sinon `nd` décimales."""
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f"{x:.{nd}f}"
