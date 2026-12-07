"""
scheduler.py — Ordonnanceur de processus simulé.

Algorithmes implémentés
-----------------------
    FCFS           First Come First Served (non préemptif)
    SJF            Shortest Job First (non préemptif)
    SRTF           Shortest Remaining Time First (SJF préemptif)
    RR             Round Robin (préemptif, quantum q)
    PRIORITY       Priorité non préemptive
    PRIORITY_P     Priorité préemptive

Conventions (identiques à celles du cours)
------------------------------------------
* Le temps est discret (entiers). Toutes les durées sont en unités de temps (u.t.).
* Priorité : plus le nombre est PETIT, plus la priorité est ÉLEVÉE (1 > 2 > 3 ...).
* Égalités : on départage par instant d'arrivée, puis par ordre de saisie.
* Préemption (SRTF / Priorité préemptive) : un processus qui arrive ne préempte
  le processus courant que s'il est STRICTEMENT meilleur (évite les commutations
  inutiles).
* Round Robin : quand un quantum se termine à l'instant t, les processus arrivés
  jusqu'à t (inclus) entrent dans la file AVANT le processus préempté.

Métriques (pour chaque processus)
---------------------------------
    temps de séjour (turnaround)   = fin - arrivée
    temps d'attente (waiting)      = séjour - durée CPU (burst)
    temps de réponse (response)    = 1er accès au CPU - arrivée
"""

from __future__ import annotations

import csv
import random
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from . import ui

IDLE = None  # identifiant utilisé pour un intervalle où le CPU est inactif


# ==========================================================================
# Structures de données
# ==========================================================================
@dataclass
class Process:
    """Un processus tel que décrit dans l'énoncé : PID, arrivée, durée CPU, priorité."""
    pid: str
    arrival: int
    burst: int
    priority: int = 0

    def __post_init__(self):
        if self.arrival < 0:
            raise ValueError(f"{self.pid} : l'instant d'arrivée doit être >= 0")
        if self.burst <= 0:
            raise ValueError(f"{self.pid} : la durée CPU doit être > 0")
        if self.priority < 0:
            raise ValueError(f"{self.pid} : la priorité doit être >= 0")


@dataclass
class Segment:
    """Un bloc du diagramme de Gantt : `pid` occupe le CPU de `start` à `end`."""
    pid: Optional[str]
    start: int
    end: int

    @property
    def length(self) -> int:
        return self.end - self.start


@dataclass
class ProcStats:
    """Résultats calculés pour un processus après l'ordonnancement."""
    pid: str
    arrival: int
    burst: int
    priority: int
    first_run: int
    completion: int

    @property
    def turnaround(self) -> int:  # temps de séjour
        return self.completion - self.arrival

    @property
    def waiting(self) -> int:  # temps d'attente
        return self.turnaround - self.burst

    @property
    def response(self) -> int:  # temps de réponse
        return self.first_run - self.arrival


@dataclass
class ScheduleResult:
    """Résultat complet d'un algorithme : Gantt + statistiques."""
    algorithm: str
    gantt: List[Segment]
    stats: List[ProcStats]
    quantum: Optional[int] = None
    order: List[str] = field(default_factory=list)  # ordre de saisie des PID

    # ---- moyennes -------------------------------------------------------
    @property
    def avg_waiting(self) -> float:
        return sum(s.waiting for s in self.stats) / len(self.stats)

    @property
    def avg_turnaround(self) -> float:
        return sum(s.turnaround for s in self.stats) / len(self.stats)

    @property
    def avg_response(self) -> float:
        return sum(s.response for s in self.stats) / len(self.stats)

    # ---- indicateurs globaux ---------------------------------------------
    @property
    def context_switches(self) -> int:
        """Nombre de passages du CPU d'un processus à un AUTRE processus."""
        pids = [s.pid for s in self.gantt if s.pid is not IDLE]
        return sum(1 for a, b in zip(pids, pids[1:]) if a != b)

    @property
    def makespan(self) -> int:
        """Durée totale : de la 1re arrivée à la fin du dernier processus."""
        return self.gantt[-1].end - min(s.arrival for s in self.stats)

    @property
    def cpu_utilization(self) -> float:
        busy = sum(s.length for s in self.gantt if s.pid is not IDLE)
        return busy / self.makespan if self.makespan else 1.0

    @property
    def throughput(self) -> float:
        """Débit : processus terminés par unité de temps."""
        return len(self.stats) / self.makespan if self.makespan else 0.0

    @property
    def label(self) -> str:
        names = {"PRIORITY": "Priorité", "PRIORITY_P": "Priorité préempt."}
        base = names.get(self.algorithm, self.algorithm)
        return f"{base} (q={self.quantum})" if self.quantum else base


# ==========================================================================
# Outils internes
# ==========================================================================
def _check(processes: List[Process]) -> None:
    if not processes:
        raise ValueError("Aucun processus à ordonnancer.")
    pids = [p.pid for p in processes]
    if len(set(pids)) != len(pids):
        raise ValueError("Les PID doivent être uniques.")


def _add_segment(gantt: List[Segment], pid, start: int, end: int, merge: bool = True) -> None:
    """Ajoute un bloc au Gantt ; fusionne avec le précédent si même PID et contigu."""
    if end <= start:
        return
    if merge and gantt and gantt[-1].pid == pid and gantt[-1].end == start:
        gantt[-1].end = end
    else:
        gantt.append(Segment(pid, start, end))


def _build_result(name, processes, gantt, first_run, completion, quantum=None) -> ScheduleResult:
    stats = [
        ProcStats(p.pid, p.arrival, p.burst, p.priority, first_run[p.pid], completion[p.pid])
        for p in processes
    ]
    return ScheduleResult(name, gantt, stats, quantum, [p.pid for p in processes])


# ==========================================================================
# Algorithmes NON préemptifs : FCFS, SJF, Priorité
# ==========================================================================
def _non_preemptive(name: str, processes: List[Process], key: Callable) -> ScheduleResult:
    """
    Moteur commun aux algorithmes non préemptifs.

    À chaque fois que le CPU se libère, on choisit parmi les processus déjà
    arrivés celui qui minimise `key(process, index)`, et on l'exécute jusqu'au bout.
    """
    _check(processes)
    index = {p.pid: i for i, p in enumerate(processes)}
    pending = list(processes)
    gantt: List[Segment] = []
    first_run: Dict[str, int] = {}
    completion: Dict[str, int] = {}
    time = 0

    while pending:
        ready = [p for p in pending if p.arrival <= time]
        if not ready:
            # CPU inactif jusqu'à la prochaine arrivée
            nxt = min(p.arrival for p in pending)
            _add_segment(gantt, IDLE, time, nxt)
            time = nxt
            continue
        p = min(ready, key=lambda x: key(x, index[x.pid]))
        first_run[p.pid] = time
        _add_segment(gantt, p.pid, time, time + p.burst, merge=False)
        time += p.burst
        completion[p.pid] = time
        pending.remove(p)

    return _build_result(name, processes, gantt, first_run, completion)


def fcfs(processes: List[Process]) -> ScheduleResult:
    """Premier arrivé, premier servi."""
    return _non_preemptive("FCFS", processes, key=lambda p, i: (p.arrival, i))


def sjf(processes: List[Process]) -> ScheduleResult:
    """Plus court d'abord (non préemptif)."""
    return _non_preemptive("SJF", processes, key=lambda p, i: (p.burst, p.arrival, i))


def priority(processes: List[Process]) -> ScheduleResult:
    """Priorité non préemptive (petit nombre = priorité haute)."""
    return _non_preemptive("PRIORITY", processes, key=lambda p, i: (p.priority, p.arrival, i))


# ==========================================================================
# Algorithmes préemptifs à base de « tic » d'horloge : SRTF, Priorité préemptive
# ==========================================================================
def _preemptive(name: str, processes: List[Process], key: Callable) -> ScheduleResult:
    """
    Moteur commun aux algorithmes préemptifs (hors Round Robin).

    On simule l'horloge unité par unité. À chaque tic, on réélit le processus
    qui minimise `key(process, remaining, is_current, index)`. Le critère
    `is_current` garantit qu'on ne préempte que si un autre est STRICTEMENT meilleur.
    """
    _check(processes)
    index = {p.pid: i for i, p in enumerate(processes)}
    remaining = {p.pid: p.burst for p in processes}
    gantt: List[Segment] = []
    first_run: Dict[str, int] = {}
    completion: Dict[str, int] = {}
    time, current = 0, None

    while len(completion) < len(processes):
        ready = [p for p in processes if p.arrival <= time and p.pid not in completion]
        if not ready:
            nxt = min(p.arrival for p in processes if p.pid not in completion)
            _add_segment(gantt, IDLE, time, nxt)
            time, current = nxt, None
            continue
        p = min(ready, key=lambda x: key(x, remaining[x.pid], x.pid == current, index[x.pid]))
        first_run.setdefault(p.pid, time)
        _add_segment(gantt, p.pid, time, time + 1)  # fusion automatique des tics
        remaining[p.pid] -= 1
        time += 1
        current = p.pid
        if remaining[p.pid] == 0:
            completion[p.pid] = time
            current = None

    return _build_result(name, processes, gantt, first_run, completion)


def srtf(processes: List[Process]) -> ScheduleResult:
    """SJF préemptif : plus court temps RESTANT d'abord."""
    return _preemptive(
        "SRTF", processes,
        key=lambda p, rem, cur, i: (rem, not cur, p.arrival, i),
    )


def priority_preemptive(processes: List[Process]) -> ScheduleResult:
    """Priorité préemptive : un processus plus prioritaire interrompt le courant."""
    return _preemptive(
        "PRIORITY_P", processes,
        key=lambda p, rem, cur, i: (p.priority, not cur, p.arrival, i),
    )


# ==========================================================================
# Round Robin
# ==========================================================================
def round_robin(processes: List[Process], quantum: int = 2) -> ScheduleResult:
    """
    Tourniquet de quantum `quantum`.

    File FIFO des processus prêts ; chaque processus s'exécute au plus `quantum`
    unités puis retourne en fin de file s'il n'a pas terminé. Les blocs du Gantt
    ne sont PAS fusionnés pour qu'on voie chaque quantum.
    """
    _check(processes)
    if quantum <= 0:
        raise ValueError("Le quantum doit être > 0")

    # ordre d'arrivée (à arrivée égale : ordre de saisie)
    arrivals = sorted(enumerate(processes), key=lambda t: (t[1].arrival, t[0]))
    arrivals = [p for _, p in arrivals]
    remaining = {p.pid: p.burst for p in processes}
    queue: deque = deque()
    gantt: List[Segment] = []
    first_run: Dict[str, int] = {}
    completion: Dict[str, int] = {}
    time, i = 0, 0

    def admit(t: int) -> None:
        """Fait entrer dans la file tous les processus arrivés jusqu'à t inclus."""
        nonlocal i
        while i < len(arrivals) and arrivals[i].arrival <= t:
            queue.append(arrivals[i])
            i += 1

    admit(time)
    while len(completion) < len(processes):
        if not queue:
            nxt = arrivals[i].arrival
            _add_segment(gantt, IDLE, time, nxt)
            time = nxt
            admit(time)
            continue
        p = queue.popleft()
        run = min(quantum, remaining[p.pid])
        first_run.setdefault(p.pid, time)
        _add_segment(gantt, p.pid, time, time + run, merge=False)
        time += run
        remaining[p.pid] -= run
        admit(time)  # les nouveaux arrivants passent AVANT le processus préempté
        if remaining[p.pid] > 0:
            queue.append(p)
        else:
            completion[p.pid] = time

    return _build_result("RR", processes, gantt, first_run, completion, quantum)


# ==========================================================================
# Point d'entrée générique
# ==========================================================================
ALGORITHMS = {
    "FCFS": fcfs,
    "SJF": sjf,
    "SRTF": srtf,
    "RR": round_robin,
    "PRIORITY": priority,
    "PRIORITY_P": priority_preemptive,
}

ALGO_NAMES = {
    "FCFS": "FCFS — Premier arrivé, premier servi",
    "SJF": "SJF — Plus court d'abord (non préemptif)",
    "SRTF": "SRTF — Plus court temps restant (SJF préemptif)",
    "RR": "RR — Round Robin (tourniquet)",
    "PRIORITY": "Priorité — non préemptive",
    "PRIORITY_P": "Priorité — préemptive",
}


def run(algorithm: str, processes: List[Process], quantum: int = 2) -> ScheduleResult:
    """Lance l'algorithme `algorithm` (clé de ALGORITHMS)."""
    algorithm = algorithm.upper()
    if algorithm not in ALGORITHMS:
        raise ValueError(f"Algorithme inconnu : {algorithm}")
    if algorithm == "RR":
        return round_robin(processes, quantum)
    return ALGORITHMS[algorithm](processes)


def compare_all(processes: List[Process], quantum: int = 2) -> List[ScheduleResult]:
    """Exécute tous les algorithmes sur le même jeu de processus."""
    return [run(a, processes, quantum) for a in ALGORITHMS]


# ==========================================================================
# Chargement / génération de processus
# ==========================================================================
def default_processes() -> List[Process]:
    """Jeu d'exemple utilisé par le mode démo (arrivées décalées + priorités)."""
    return [
        Process("P1", 0, 7, 3),
        Process("P2", 2, 4, 1),
        Process("P3", 4, 1, 4),
        Process("P4", 5, 4, 2),
        Process("P5", 6, 3, 5),
    ]


def load_csv(path: str) -> List[Process]:
    """
    Charge un fichier CSV : pid,arrivee,duree[,priorite]
    Les lignes vides et celles commençant par # sont ignorées ; une éventuelle
    ligne d'en-tête (non numérique) est sautée automatiquement.
    """
    procs: List[Process] = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.reader(f):
            row = [c.strip() for c in row]
            if not row or not row[0] or row[0].startswith("#"):
                continue
            if len(row) < 3:
                raise ValueError(f"Ligne CSV invalide (3 colonnes minimum) : {row}")
            if not row[1].lstrip("-").isdigit():  # en-tête
                continue
            prio = int(row[3]) if len(row) > 3 and row[3] else 0
            procs.append(Process(row[0], int(row[1]), int(row[2]), prio))
    _check(procs)
    return procs


def random_processes(n: int = 5, seed: Optional[int] = None,
                     max_arrival: int = 10, max_burst: int = 10, max_prio: int = 5) -> List[Process]:
    """Génère `n` processus aléatoires (graine `seed` pour reproduire un tirage)."""
    rng = random.Random(seed)
    procs = [
        Process(f"P{k}", rng.randint(0, max_arrival), rng.randint(1, max_burst), rng.randint(1, max_prio))
        for k in range(1, n + 1)
    ]
    procs[0].arrival = 0  # le premier arrive à t=0 pour éviter un long temps mort
    return procs


# ==========================================================================
# Affichage texte
# ==========================================================================
def format_processes(processes: List[Process]) -> str:
    return ui.table(
        ["PID", "Arrivée", "Durée CPU", "Priorité"],
        [[p.pid, p.arrival, p.burst, p.priority] for p in processes],
    )


def format_gantt(result: ScheduleResult, max_width: int = 96) -> str:
    """
    Diagramme de Gantt en texte :

        ┌──────────┬──────┬────┐
        │    P1    │  P2  │ P3 │
        └──────────┴──────┴────┘
        0          5      8    10
    """
    total = result.gantt[-1].end - result.gantt[0].start
    scale = max(1, min(4, max_width // max(total, 1)))  # caractères par u.t.
    colors = {pid: k for k, pid in enumerate(result.order)}

    widths = []
    for seg in result.gantt:
        name = seg.pid if seg.pid is not IDLE else "idle"
        w = max(seg.length * scale, len(name) + 2, len(str(seg.end)) + 1)
        widths.append(w)

    top = "┌" + "┬".join("─" * w for w in widths) + "┐"
    bot = "└" + "┴".join("─" * w for w in widths) + "┘"
    mid = "│"
    for seg, w in zip(result.gantt, widths):
        if seg.pid is IDLE:
            mid += ui.dim(ui.pad("idle", w, "^"))
        else:
            mid += ui.bg_for(colors.get(seg.pid, 0), ui.pad(seg.pid, w, "^"))
        mid += "│"

    # graduations : chaque instant est aligné sous le séparateur correspondant
    axis = str(result.gantt[0].start)
    pos = 0
    for seg, w in zip(result.gantt, widths):
        pos += w + 1
        label = str(seg.end)
        axis = axis.ljust(pos) + label if len(axis) <= pos else axis + " " + label
    return "\n".join([top, mid, bot, axis])


def format_stats(result: ScheduleResult) -> str:
    rows = [
        [s.pid, s.arrival, s.burst, s.priority, s.completion, s.turnaround, s.waiting, s.response]
        for s in result.stats
    ]
    t = ui.table(
        ["PID", "Arrivée", "Burst", "Prio", "Fin", "Séjour", "Attente", "Réponse"], rows
    )
    summary = (
        f"  Temps d'attente moyen : {ui.bold(ui.fmt(result.avg_waiting))} u.t.\n"
        f"  Temps de séjour moyen : {ui.bold(ui.fmt(result.avg_turnaround))} u.t.\n"
        f"  Temps de réponse moyen: {ui.fmt(result.avg_response)} u.t.\n"
        f"  Commutations de contexte : {result.context_switches}   |   "
        f"Utilisation CPU : {result.cpu_utilization * 100:.1f} %   |   "
        f"Débit : {result.throughput:.3f} proc/u.t."
    )
    return t + "\n" + summary


def format_result(result: ScheduleResult) -> str:
    head = ui.subtitle(f"Diagramme de Gantt — {result.label}")
    return f"{head}\n{format_gantt(result)}\n{format_stats(result)}"


def format_comparison(results: List[ScheduleResult]) -> str:
    best_w = min(r.avg_waiting for r in results)
    best_t = min(r.avg_turnaround for r in results)
    rows = []
    for r in results:
        w = ui.fmt(r.avg_waiting)
        t = ui.fmt(r.avg_turnaround)
        rows.append([
            r.label,
            ui.green(w + " ★") if abs(r.avg_waiting - best_w) < 1e-9 else w,
            ui.green(t + " ★") if abs(r.avg_turnaround - best_t) < 1e-9 else t,
            ui.fmt(r.avg_response),
            r.context_switches,
        ])
    return ui.table(
        ["Algorithme", "Attente moy.", "Séjour moy.", "Réponse moy.", "Commutations"],
        rows, aligns=["<", ">", ">", ">", ">"],
    ) + "\n  ★ = meilleur résultat"


# ==========================================================================
# Export graphique (optionnel : nécessite matplotlib)
# ==========================================================================
def save_gantt_png(results, path: str) -> Optional[str]:
    """
    Enregistre un ou plusieurs diagrammes de Gantt en image PNG.
    Retourne le chemin, ou None si matplotlib n'est pas installé.
    """
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None

    if isinstance(results, ScheduleResult):
        results = [results]
    # palette catégorielle validée (daltonisme) ; ordre fixe : 1 couleur = 1 processus
    palette = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4",
               "#008300", "#6250d6", "#e34948"]
    dark_text = {"#1baf7a", "#eda100", "#e87ba4"}  # fonds clairs : étiquette sombre
    order = results[0].order
    color = {pid: palette[k % len(palette)] for k, pid in enumerate(order)}
    end = max(r.gantt[-1].end for r in results)

    fig, axes = plt.subplots(len(results), 1, figsize=(10, 1.05 * len(results) + 0.6), squeeze=False)
    for ax, r in zip(axes[:, 0], results):
        for seg in r.gantt:
            if seg.pid is IDLE:
                ax.barh(0, seg.length, left=seg.start, color="#eeeeee", edgecolor="#999999", hatch="//")
            else:
                c = color[seg.pid]
                ax.barh(0, seg.length, left=seg.start, color=c, edgecolor="white", linewidth=2)
                ax.text(seg.start + seg.length / 2, 0, seg.pid, ha="center", va="center",
                        color="#0b0b0b" if c in dark_text else "white", fontsize=9, fontweight="bold")
        ax.set_yticks([0])
        ax.set_yticklabels([r.label], fontsize=9)
        ax.set_xlim(0, end)
        ax.set_ylim(-0.5, 0.5)
        ticks = sorted({s.start for s in r.gantt} | {s.end for s in r.gantt})
        ax.set_xticks(ticks)
        ax.tick_params(axis="x", labelsize=7)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
    axes[-1, 0].set_xlabel("Temps (u.t.)")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path
