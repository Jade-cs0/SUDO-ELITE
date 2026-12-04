#!/usr/bin/env python3
"""
main.py — Point d'entrée d'esinos.

Exemples :
    python main.py                       # menu interactif
    python main.py --demo                # démo de soutenance (pause entre les étapes)
    python main.py --demo --no-pause     # démo d'une traite (ex. pour l'enregistrer)
    python main.py --demo --section mem  # seulement la partie mémoire
    python main.py --no-color            # sans couleurs ANSI
"""

import argparse
import os
import sys

# Sous Windows, active l'UTF-8 et les séquences ANSI dans la console.
if os.name == "nt":
    os.system("")
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

from esinos import menu, ui  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="esinos",
        description="esinos — noyau de système d'exploitation simulé "
                    "(ordonnanceur, mémoire paginée, système de fichiers à inodes)",
    )
    parser.add_argument("--demo", action="store_true", help="lancer la démonstration de soutenance")
    parser.add_argument("--no-pause", action="store_true", help="démo sans pause entre les étapes")
    parser.add_argument("--section", nargs="+", choices=["sched", "mem", "fs"],
                        default=["sched", "mem", "fs"], help="parties de la démo à exécuter")
    parser.add_argument("--disk", default="disk.img", help="fichier-disque du système de fichiers")
    parser.add_argument("--no-color", action="store_true", help="désactiver les couleurs")
    parser.add_argument("--color", action="store_true", help="forcer les couleurs (même redirigé)")
    args = parser.parse_args()

    if args.no_color:
        ui.set_color(False)
    elif args.color:
        ui.set_color(True)

    if args.demo:
        try:
            menu.demo(interactive=not args.no_pause, sections=args.section)
        except menu.Quit:
            print(ui.dim("Démo interrompue."))
    else:
        menu.main_menu(args.disk)


if __name__ == "__main__":
    main()
