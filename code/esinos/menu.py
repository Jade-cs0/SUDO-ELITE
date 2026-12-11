"""
menu.py — Menu interactif intégré + mode démonstration (soutenance).

Le menu relie les deux sous-systèmes du noyau simulé :
    1. ordonnanceur   (esinos.scheduler)
    2. mémoire        (esinos.memory)

Le mode démo (`python main.py --demo`) enchaîne exactement les points demandés
pour la soutenance, avec une pause entre chaque étape.
"""

from __future__ import annotations

import os
import sys
from typing import List, Optional

from . import __version__, memory as mem, scheduler as sch, ui

BANNER = r"""
   ___  ___ (_)_ __   ___  ___
  / _ \/ __|| | '_ \ / _ \/ __|
 |  __/\__ \| | | | | (_) \__ \
  \___||___/|_|_| |_|\___/|___/   noyau de système d'exploitation simulé
"""


class Quit(Exception):
    """Levée quand l'utilisateur ferme l'entrée (Ctrl+D / Ctrl+C)."""


# ==========================================================================
# Saisie robuste
# ==========================================================================
def ask(prompt: str, default: Optional[str] = None) -> str:
    suffix = f" [{default}]" if default is not None else ""
    try:
        ans = input(f"{ui.cyan('?')} {prompt}{ui.dim(suffix)} : ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        raise Quit
    return ans if ans else (default or "")


def ask_int(prompt: str, default: Optional[int] = None, lo: Optional[int] = None,
            hi: Optional[int] = None) -> int:
    while True:
        raw = ask(prompt, None if default is None else str(default))
        try:
            v = int(raw)
        except ValueError:
            print(ui.red("  → entier attendu"))
            continue
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            bornes = f"[{lo if lo is not None else '-∞'} ; {hi if hi is not None else '+∞'}]"
            print(ui.red(f"  → valeur hors limites {bornes}"))
            continue
        return v


def ask_float(prompt: str, default: float) -> float:
    while True:
        raw = ask(prompt, str(default)).replace(",", ".")
        try:
            return float(raw)
        except ValueError:
            print(ui.red("  → nombre attendu"))


def ask_yes(prompt: str, default: bool = True) -> bool:
    ans = ask(prompt + " (o/n)", "o" if default else "n").lower()
    return ans.startswith(("o", "y"))


def pause(enabled: bool = True) -> None:
    if not enabled:
        return
    try:
        input(ui.dim("  [Entrée pour continuer]"))
    except (EOFError, KeyboardInterrupt):
        print()
        raise Quit


def choose(title: str, options: List[str]) -> str:
    """Affiche un menu numéroté ; retourne le numéro choisi sous forme de texte."""
    print(ui.title(title))
    for k, label in enumerate(options, 1):
        print(f"  {ui.bold(str(k)):>3}. {label}")
    print(f"  {ui.bold('0'):>3}. {'Retour' if title != 'Menu principal' else 'Quitter'}")
    return ask("Votre choix")


def error(e: Exception) -> None:
    print(ui.red(f"  ✗ {e}"))


# ==========================================================================
# 1. Ordonnanceur
# ==========================================================================
class SchedulerMenu:
    def __init__(self):
        self.processes = sch.default_processes()
        self.quantum = 2

    def run(self):
        while True:
            print(ui.subtitle("Processus courants") + f"   (quantum RR = {self.quantum})")
            print(sch.format_processes(self.processes))
            c = choose("Ordonnanceur de processus", [
                "Charger le jeu d'exemple",
                "Saisir les processus au clavier",
                "Charger un fichier CSV (pid,arrivee,duree,priorite)",
                "Générer des processus aléatoires",
                "Changer le quantum du Round Robin",
                "Lancer UN algorithme (Gantt + temps moyens)",
                "Diagrammes de Gantt FCFS / SJF / RR",
                "Comparer TOUS les algorithmes",
                "Exporter les Gantt en image PNG",
            ])
            try:
                if c == "0":
                    return
                elif c == "1":
                    self.processes = sch.default_processes()
                elif c == "2":
                    self.input_processes()
                elif c == "3":
                    path = ask("Chemin du fichier CSV", "exemples/processus.csv")
                    self.processes = sch.load_csv(path)
                    print(ui.green(f"  ✓ {len(self.processes)} processus chargés"))
                elif c == "4":
                    n = ask_int("Nombre de processus", 5, 1, 26)
                    seed = ask("Graine (vide = aléatoire)", "")
                    self.processes = sch.random_processes(n, int(seed) if seed else None)
                elif c == "5":
                    self.quantum = ask_int("Quantum", self.quantum, 1)
                elif c == "6":
                    self.run_one()
                elif c == "7":
                    for a in ("FCFS", "SJF", "RR"):
                        print(sch.format_result(sch.run(a, self.processes, self.quantum)))
                    pause()
                elif c == "8":
                    self.compare()
                elif c == "9":
                    self.export()
                else:
                    print(ui.red("  Choix invalide"))
            except (ValueError, OSError) as e:
                error(e)

    def input_processes(self):
        n = ask_int("Nombre de processus", 4, 1, 26)
        procs = []
        for k in range(1, n + 1):
            print(ui.bold(f"  Processus P{k}"))
            pid = ask("    PID", f"P{k}")
            arr = ask_int("    Instant d'arrivée", 0, 0)
            burst = ask_int("    Durée CPU (burst)", 1, 1)
            prio = ask_int("    Priorité (1 = la plus haute)", 1, 0)
            procs.append(sch.Process(pid, arr, burst, prio))
        sch._check(procs)
        self.processes = procs

    def run_one(self):
        keys = list(sch.ALGORITHMS)
        for k, a in enumerate(keys, 1):
            print(f"    {k}. {sch.ALGO_NAMES[a]}")
        idx = ask_int("Algorithme", 1, 1, len(keys))
        algo = keys[idx - 1]
        if algo == "RR":
            self.quantum = ask_int("Quantum", self.quantum, 1)
        print(sch.format_result(sch.run(algo, self.processes, self.quantum)))
        pause()

    def compare(self):
        results = sch.compare_all(self.processes, self.quantum)
        for r in results:
            print(ui.subtitle(r.label))
            print(sch.format_gantt(r))
        print(ui.subtitle("Comparaison des temps moyens"))
        print(sch.format_comparison(results))
        pause()

    def export(self):
        results = sch.compare_all(self.processes, self.quantum)
        path = ask("Fichier PNG", "gantt.png")
        out = sch.save_gantt_png(results, path)
        if out:
            print(ui.green(f"  ✓ Diagrammes enregistrés dans {os.path.abspath(out)}"))
        else:
            print(ui.yellow("  matplotlib n'est pas installé (pip install matplotlib) — "
                            "les Gantt texte restent disponibles."))


# ==========================================================================
# 2. Mémoire
# ==========================================================================
class MemoryMenu:
    def __init__(self):
        self.refs = list(mem.SILBERSCHATZ)
        self.nframes = 3
        self.mmu_cfg = dict(page_size=1024, num_pages=16, num_frames=4, tlb_size=3, policy="LRU")
        self.timing = mem.TimingModel()

    def new_mmu(self) -> mem.MMU:
        return mem.MMU(timing=self.timing, **self.mmu_cfg)

    def run(self):
        while True:
            print(ui.subtitle("Chaîne de références") + f" ({len(self.refs)} réf., {self.nframes} cadres) : "
                  + " ".join(map(str, self.refs)))
            c = choose("Gestionnaire mémoire", [
                "Changer la chaîne de références / le nombre de cadres",
                "Remplacement PAS À PAS (FIFO / LRU / Optimal)",
                "Comparer FIFO / LRU / Optimal sur la même chaîne",
                "Anomalie de Belady (FIFO avec 1 à 7 cadres)",
                "Traduire des adresses logiques (MMU + TLB)",
                "Simulation MMU complète + EAT mesuré",
                "Calculateur EAT (TLB et défauts de page)",
                "Configurer la MMU",
            ])
            try:
                if c == "0":
                    return
                elif c == "1":
                    self.change_refs()
                elif c == "2":
                    self.step_by_step()
                elif c == "3":
                    self.compare()
                elif c == "4":
                    self.belady()
                elif c == "5":
                    self.translate_interactive()
                elif c == "6":
                    self.mmu_simulation()
                elif c == "7":
                    self.eat_calculator()
                elif c == "8":
                    self.configure()
                else:
                    print(ui.red("  Choix invalide"))
            except ValueError as e:
                error(e)

    def change_refs(self):
        print("    1. Chaîne du cours (Silberschatz)\n    2. Chaîne de Belady\n"
              "    3. Saisir une chaîne\n    4. Chaîne aléatoire (avec localité)")
        c = ask_int("Choix", 1, 1, 4)
        if c == 1:
            self.refs = list(mem.SILBERSCHATZ)
        elif c == 2:
            self.refs = list(mem.BELADY)
        elif c == 3:
            self.refs = mem.parse_refs(ask("Pages séparées par des espaces", "7 0 1 2 0 3 0 4"))
        else:
            self.refs = mem.random_refs(ask_int("Longueur", 20, 1, 200), ask_int("Nombre de pages", 8, 1, 50))
        self.nframes = ask_int("Nombre de cadres", self.nframes, 1, 20)

    def step_by_step(self, algo: Optional[str] = None, interactive: bool = True):
        if algo is None:
            print("    1. FIFO\n    2. LRU\n    3. Optimal")
            algo = mem.ALGORITHMS[ask_int("Algorithme", 1, 1, 3) - 1]
        res = mem.simulate(self.refs, self.nframes, algo)
        print(ui.subtitle(f"{algo} pas à pas — {self.nframes} cadres"))
        print(ui.dim("  (Entrée = pas suivant, 'f' + Entrée = aller à la fin)") if interactive else "")
        auto = not interactive
        for step in res.steps:
            print(mem.format_step(step, algo))
            if not auto:
                try:
                    if input().strip().lower() == "f":
                        auto = True
                except (EOFError, KeyboardInterrupt):
                    raise Quit
        print(ui.subtitle("Récapitulatif"))
        print(mem.format_grid(res))
        if interactive:
            pause()

    def compare(self, interactive: bool = True):
        results = mem.compare(self.refs, self.nframes)
        for r in results:
            print(ui.subtitle(f"{r.algorithm}"))
            print(mem.format_grid(r))
        print(ui.subtitle(f"Comparaison ({self.nframes} cadres)"))
        print(mem.format_comparison(results))
        if interactive:
            pause()

    def belady(self, refs: Optional[List[int]] = None, interactive: bool = True):
        refs = refs or self.refs
        table = mem.faults_by_frames(refs, 7)
        rows = [[n] + [table[a][n - 1] for a in mem.ALGORITHMS] for n in range(1, 8)]
        print(ui.subtitle("Défauts de page selon le nombre de cadres"))
        print("  Chaîne : " + " ".join(map(str, refs)))
        print(ui.table(["Cadres"] + list(mem.ALGORITHMS), rows))
        cases = mem.belady_cases(refs, 7)
        if cases:
            for n in cases:
                print(ui.yellow(f"  ⚠ Anomalie de Belady : FIFO fait {table['FIFO'][n - 1]} défauts avec {n} cadres "
                                f"mais {table['FIFO'][n]} avec {n + 1} cadres !"))
        else:
            print(ui.dim("  Pas d'anomalie de Belady sur cette chaîne (essayez la chaîne de Belady)."))
        print(ui.dim("  LRU et Optimal sont des algorithmes « à pile » : ils n'ont jamais cette anomalie."))
        if interactive:
            pause()

    def translate_interactive(self):
        mmu = self.new_mmu()
        print("  " + mmu.describe())
        print(ui.dim(f"  Adresses valides : 0 à {mmu.logical_size - 1} (décimal ou 0x...). Vide = terminer."))
        while True:
            raw = ask("Adresse logique", "")
            if not raw:
                break
            try:
                addr = int(raw, 0)
            except ValueError:
                error(ValueError(f"« {raw} » n'est pas une adresse (décimal ou 0x...)"))
                continue
            try:
                print(mmu.format_translation(mmu.translate(addr)))
            except ValueError as e:
                error(e)
        if mmu.history:
            print(mmu.format_tables())
            print(mmu.format_stats())
            pause()

    def mmu_simulation(self, interactive: bool = True, count: Optional[int] = None):
        mmu = self.new_mmu()
        addrs = mem.demo_addresses(mmu)
        print("  " + mmu.describe())
        print(ui.dim("  Suite d'adresses construite sur la chaîne du cours (pages 7 0 1 2 0 3 ...)"))
        pages = [mmu.split(a)[0] for a in addrs]
        show = len(addrs) if count is None else count
        for k, a in enumerate(addrs):
            tr = mmu.translate(a, pages[k + 1:])
            if k < show:
                print(mmu.format_translation(tr))
        if show < len(addrs):
            print(ui.dim(f"  ... {len(addrs) - show} autres traductions effectuées"))
        print(mmu.format_tables())
        print(ui.subtitle("Statistiques et EAT"))
        print(mmu.format_stats())
        if interactive:
            pause()

    def eat_calculator(self, interactive: bool = True):
        print(ui.subtitle("EAT avec TLB"))
        e = ask_float("Temps de recherche TLB ε (ns)", self.timing.tlb_time) if interactive else 20.0
        m = ask_float("Temps d'accès mémoire m (ns)", self.timing.mem_time) if interactive else 100.0
        alphas = [0.80, 0.90, 0.98]
        if interactive:
            alphas = [ask_float("Taux de succès TLB α (0..1)", 0.8)] + [0.9, 0.98]
        rows = []
        for a in alphas:
            v = mem.eat_tlb(a, e, m)
            rows.append([f"{a:.2f}", f"{a:.2f}×{e + m:g} + {1 - a:.2f}×{e + 2 * m:g}",
                         f"{v:.1f}", f"+{(v / m - 1) * 100:.0f} %"])
        print(ui.table(["α", "α(ε+m) + (1−α)(ε+2m)", "EAT (ns)", "Ralentissement"], rows,
                       aligns=[">", "<", ">", ">"]))

        print(ui.subtitle("EAT avec défauts de page"))
        ma = ask_float("Temps d'accès mémoire (ns)", 200.0) if interactive else 200.0
        tf = ask_float("Temps de traitement d'un défaut (ns)", 8_000_000.0) if interactive else 8_000_000.0
        rows = []
        for p in (0.0, 1e-6, 1e-5, 1e-3):
            v = mem.eat_paging(p, ma, tf)
            rows.append([f"{p:g}", f"{v:,.1f}".replace(",", " "), f"×{v / ma:.1f}"])
        print(ui.table(["p", "EAT = (1−p)·m + p·T (ns)", "Facteur"], rows))
        pmax = mem.max_fault_rate(ma, tf, 0.10)
        print(f"  Pour un ralentissement < 10 % il faut p < {ui.bold(f'{pmax:.2e}')} "
              f"(≈ 1 défaut pour {1 / pmax:,.0f} accès)".replace(",", " "))
        if interactive:
            pause()

    def configure(self):
        c = self.mmu_cfg
        c["page_size"] = ask_int("Taille de page (puissance de 2, octets)", c["page_size"], 16)
        c["num_pages"] = ask_int("Nombre de pages logiques", c["num_pages"], 1, 4096)
        c["num_frames"] = ask_int("Nombre de cadres physiques", c["num_frames"], 1, 4096)
        c["tlb_size"] = ask_int("Entrées TLB (0 = pas de TLB)", c["tlb_size"], 0, 256)
        c["policy"] = ask("Politique de remplacement (FIFO/LRU/OPTIMAL)", c["policy"]).upper()
        self.timing.tlb_time = ask_float("ε : temps TLB (ns)", self.timing.tlb_time)
        self.timing.mem_time = ask_float("m : temps mémoire (ns)", self.timing.mem_time)
        self.timing.fault_time = ask_float("T : temps d'un défaut de page (ns)", self.timing.fault_time)
        self.new_mmu()  # validation immédiate des paramètres
        print(ui.green("  ✓ Configuration enregistrée"))


# ==========================================================================
# Mode démonstration (soutenance)
# ==========================================================================
def demo(interactive: bool = True, sections=("sched", "mem")) -> None:
    """Déroule les deux démonstrations demandées : ordonnanceur et mémoire."""
    p = interactive

    if "sched" in sections:
        print(ui.title("DÉMO 1 — Ordonnanceur : Gantt FCFS / SJF / RR"))
        procs = sch.default_processes()
        print(sch.format_processes(procs))
        pause(p)
        for algo in ("FCFS", "SJF", "RR"):
            print(sch.format_result(sch.run(algo, procs, quantum=2)))
            pause(p)
        print(ui.subtitle("Bonus : comparaison avec SRTF et les priorités"))
        print(sch.format_comparison(sch.compare_all(procs, 2)))
        pause(p)

    if "mem" in sections:
        print(ui.title("DÉMO 2 — Mémoire : éviction FIFO pas à pas, puis comparaison avec LRU"))
        m = MemoryMenu()
        print("  Chaîne de références : " + " ".join(map(str, m.refs)) + f"   |   {m.nframes} cadres")
        m.step_by_step("FIFO", interactive=p)   # Entrée à chaque référence en mode interactif
        print(ui.subtitle("LRU sur la même chaîne"))
        print(mem.format_grid(mem.simulate(m.refs, m.nframes, "LRU")))
        print(ui.subtitle("Optimal (référence théorique)"))
        print(mem.format_grid(mem.simulate(m.refs, m.nframes, "OPTIMAL")))
        print(ui.subtitle("Bilan"))
        print(mem.format_comparison(mem.compare(m.refs, m.nframes)))
        pause(p)
        m.belady(mem.BELADY, interactive=False)
        pause(p)
        print(ui.title("Traduction logique → physique avec TLB, puis EAT"))
        m.mmu_simulation(interactive=False, count=6)
        pause(p)
        m.eat_calculator(interactive=False)
        pause(p)

    print(ui.title("Fin de la démonstration"))


# ==========================================================================
# Menu principal
# ==========================================================================
def about() -> None:
    print(ui.title("À propos"))
    print(f"  esinos v{__version__} — Projet 4, Systèmes d'Exploitation (ESIN / UIR)")
    print("  Simulation en espace utilisateur d'un noyau : ordonnanceur, gestionnaire mémoire")
    print("  paginé avec TLB (pagination, FIFO / LRU / Optimal, EAT).")
    print("  100 % Python standard ; matplotlib optionnel pour l'export PNG des Gantt.")


def main_menu() -> None:
    print(ui.cyan(BANNER))
    sched, memory = SchedulerMenu(), MemoryMenu()

    try:
        while True:
            c = choose("Menu principal", [
                "Ordonnanceur de processus",
                "Gestionnaire mémoire",
                "Démonstration complète (soutenance)",
                "À propos",
            ])
            if c == "0":
                break
            elif c == "1":
                sched.run()
            elif c == "2":
                memory.run()
            elif c == "3":
                demo(interactive=True)
            elif c == "4":
                about()
            else:
                print(ui.red("  Choix invalide"))
    except Quit:
        pass

    print(ui.dim("Au revoir."))
    sys.exit(0)
