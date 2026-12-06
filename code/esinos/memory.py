"""
memory.py — Gestionnaire mémoire simulé (pagination à la demande).

Contenu
-------
1. Politiques de remplacement de pages : FIFO, LRU, Optimal (Belady / OPT)
   - simulation pas à pas sur une chaîne de références
   - tableau « cadres × temps » classique et comptage des défauts de page
   - mise en évidence de l'anomalie de Belady (FIFO)
2. MMU (Memory Management Unit) simulée
   - traduction adresse logique -> (n° de page, déplacement) -> cadre -> adresse physique
   - table des pages (bit de validité) + TLB associative à remplacement LRU
   - pagination à la demande : défaut de page -> chargement, éviction si mémoire pleine
3. EAT (Effective Access Time / temps d'accès effectif)
   - avec TLB  : EAT = α(ε + m) + (1 − α)(ε + 2m)
   - avec défauts de page : EAT = (1 − p)·m + p·T_défaut
   - modèle complet mesuré sur la simulation

Vocabulaire
-----------
    page   : bloc de taille fixe de l'espace d'adressage LOGIQUE d'un processus
    cadre  : bloc de même taille de la mémoire PHYSIQUE (frame)
    défaut de page : la page demandée n'est pas en mémoire (bit valide = 0)
"""

from __future__ import annotations

import math
import random
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from . import ui

ALGORITHMS = ("FIFO", "LRU", "OPTIMAL")


# ==========================================================================
# 1. Politiques de remplacement
# ==========================================================================
class ReplacementPolicy:
    """
    Interface commune. La politique est prévenue de chaque chargement, accès
    et éviction, et choisit la victime quand tous les cadres sont occupés.
    """
    name = "?"

    def loaded(self, page: int, t: int) -> None: ...
    def accessed(self, page: int, t: int) -> None: ...
    def evicted(self, page: int) -> None: ...

    def victim(self, resident: Sequence[int], t: int, future: Sequence[int]) -> int:
        raise NotImplementedError

    def state(self, resident: Sequence[int], t: int, future: Sequence[int]) -> str:
        """Description lisible de l'état interne (pour l'affichage pas à pas)."""
        return ""


class FIFOPolicy(ReplacementPolicy):
    """Victime = la page chargée depuis le plus longtemps (file d'attente)."""
    name = "FIFO"

    def __init__(self):
        self.queue: deque = deque()

    def loaded(self, page, t):
        self.queue.append(page)

    def evicted(self, page):
        self.queue.remove(page)

    def victim(self, resident, t, future):
        return self.queue[0]

    def state(self, resident, t, future):
        return "file FIFO (plus ancienne → plus récente) : [" + ", ".join(map(str, self.queue)) + "]"


class LRUPolicy(ReplacementPolicy):
    """Victime = la page utilisée il y a le plus longtemps (Least Recently Used)."""
    name = "LRU"

    def __init__(self):
        self.last_use: Dict[int, int] = {}

    def loaded(self, page, t):
        self.last_use[page] = t

    def accessed(self, page, t):
        self.last_use[page] = t

    def evicted(self, page):
        self.last_use.pop(page, None)

    def victim(self, resident, t, future):
        return min(resident, key=lambda p: self.last_use[p])

    def state(self, resident, t, future):
        stack = sorted(resident, key=lambda p: self.last_use[p])
        return "pile LRU (moins récente → plus récente) : [" + ", ".join(map(str, stack)) + "]"


class OptimalPolicy(ReplacementPolicy):
    """
    Victime = la page dont la prochaine utilisation est la plus lointaine
    (ou qui ne sera plus jamais utilisée). Irréalisable en pratique car il faut
    connaître le futur : sert de référence (borne inférieure du nombre de défauts).
    À égalité (plusieurs pages jamais réutilisées) : la plus anciennement chargée.
    """
    name = "OPTIMAL"

    def __init__(self):
        self.load_time: Dict[int, int] = {}

    def loaded(self, page, t):
        self.load_time[page] = t

    def evicted(self, page):
        self.load_time.pop(page, None)

    @staticmethod
    def next_use(page: int, future: Sequence[int]) -> float:
        for k, p in enumerate(future):
            if p == page:
                return k + 1
        return math.inf

    def victim(self, resident, t, future):
        return max(resident, key=lambda p: (self.next_use(p, future), -self.load_time[p]))

    def state(self, resident, t, future):
        parts = []
        for p in resident:
            d = self.next_use(p, future)
            parts.append(f"{p}→{'jamais' if d == math.inf else '+' + str(int(d))}")
        return "prochaine utilisation : " + ", ".join(parts)


def make_policy(name: str) -> ReplacementPolicy:
    name = name.upper()
    if name == "FIFO":
        return FIFOPolicy()
    if name == "LRU":
        return LRUPolicy()
    if name in ("OPT", "OPTIMAL"):
        return OptimalPolicy()
    raise ValueError(f"Politique inconnue : {name}")


# ==========================================================================
# Simulation sur une chaîne de références
# ==========================================================================
@dataclass
class RefStep:
    """Un pas de la simulation : référence à `page` à l'instant `t`."""
    t: int
    page: int
    hit: bool
    frames: List[Optional[int]]          # contenu des cadres APRÈS ce pas
    frame_index: Optional[int] = None    # cadre utilisé (si défaut)
    victim: Optional[int] = None         # page évincée (si remplacement)
    state_before: str = ""               # état de la politique avant décision


@dataclass
class ReplacementResult:
    algorithm: str
    nframes: int
    refs: List[int]
    steps: List[RefStep]

    @property
    def faults(self) -> int:
        return sum(1 for s in self.steps if not s.hit)

    @property
    def hits(self) -> int:
        return len(self.steps) - self.faults

    @property
    def fault_rate(self) -> float:
        return self.faults / len(self.steps) if self.steps else 0.0

    @property
    def hit_rate(self) -> float:
        return 1 - self.fault_rate

    @property
    def replacements(self) -> int:
        return sum(1 for s in self.steps if s.victim is not None)


def simulate(refs: Sequence[int], nframes: int, algorithm: str) -> ReplacementResult:
    """
    Simule la politique `algorithm` sur la chaîne `refs` avec `nframes` cadres.

    Règles de placement : une page chargée va dans le premier cadre libre ;
    en cas de remplacement, elle prend le cadre de la victime.
    """
    if nframes <= 0:
        raise ValueError("Le nombre de cadres doit être > 0")
    policy = make_policy(algorithm)
    frames: List[Optional[int]] = [None] * nframes
    steps: List[RefStep] = []

    for t, page in enumerate(refs):
        resident = [p for p in frames if p is not None]
        future = refs[t + 1:]
        state = policy.state(resident, t, future) if resident else ""
        if page in frames:                                   # succès (hit)
            policy.accessed(page, t)
            steps.append(RefStep(t, page, True, list(frames), state_before=state))
            continue
        # défaut de page
        victim = None
        if None in frames:                                   # cadre libre
            idx = frames.index(None)
        else:                                                # remplacement
            victim = policy.victim(resident, t, future)
            idx = frames.index(victim)
            policy.evicted(victim)
        frames[idx] = page
        policy.loaded(page, t)
        steps.append(RefStep(t, page, False, list(frames), idx, victim, state))

    return ReplacementResult(policy.name, nframes, list(refs), steps)


def compare(refs: Sequence[int], nframes: int) -> List[ReplacementResult]:
    return [simulate(refs, nframes, a) for a in ALGORITHMS]


def faults_by_frames(refs: Sequence[int], max_frames: int = 7) -> Dict[str, List[int]]:
    """Nombre de défauts pour 1..max_frames cadres, pour chaque algorithme."""
    return {a: [simulate(refs, n, a).faults for n in range(1, max_frames + 1)] for a in ALGORITHMS}


def belady_cases(refs: Sequence[int], max_frames: int = 7) -> List[int]:
    """Valeurs de n pour lesquelles FIFO fait PLUS de défauts avec n+1 cadres qu'avec n."""
    f = faults_by_frames(refs, max_frames)["FIFO"]
    return [n + 1 for n in range(len(f) - 1) if f[n + 1] > f[n]]


# ---- chaînes de références d'exemple -------------------------------------
SILBERSCHATZ = [7, 0, 1, 2, 0, 3, 0, 4, 2, 3, 0, 3, 2, 1, 2, 0, 1, 7, 0, 1]
BELADY = [1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5]


def parse_refs(text: str) -> List[int]:
    """'7 0 1 2' ou '7,0,1,2' -> [7, 0, 1, 2]"""
    tokens = text.replace(",", " ").replace(";", " ").split()
    refs = [int(x) for x in tokens]
    if not refs or any(r < 0 for r in refs):
        raise ValueError("La chaîne doit contenir des numéros de page >= 0")
    return refs


def random_refs(n: int = 20, pages: int = 8, seed: Optional[int] = None, locality: float = 0.6) -> List[int]:
    """Chaîne aléatoire avec localité : `locality` = probabilité de rester près de la page précédente."""
    rng = random.Random(seed)
    refs = [rng.randrange(pages)]
    for _ in range(n - 1):
        if rng.random() < locality:
            refs.append(max(0, min(pages - 1, refs[-1] + rng.choice((-1, 0, 1)))))
        else:
            refs.append(rng.randrange(pages))
    return refs


# ---- affichage -----------------------------------------------------------
def format_step(step: RefStep, algorithm: str) -> str:
    """Une ligne d'explication pour l'affichage pas à pas."""
    cells = " ".join(
        ui.pad("·" if p is None else
               (ui.red(str(p)) if (not step.hit and i == step.frame_index) else
                ui.green(str(p)) if (step.hit and p == step.page) else str(p)), 3, ">")
        for i, p in enumerate(step.frames)
    )
    head = f"t={step.t:<3} réf {ui.bold(str(step.page)):>3}  [{cells} ]  "
    if step.hit:
        msg = ui.green("SUCCÈS") + f" — la page {step.page} est déjà en mémoire"
    elif step.victim is None:
        msg = ui.red("DÉFAUT") + f" — cadre {step.frame_index} libre, on y charge la page {step.page}"
    else:
        why = {
            "FIFO": "la plus anciennement chargée",
            "LRU": "la moins récemment utilisée",
            "OPTIMAL": "prochaine utilisation la plus lointaine",
        }[algorithm]
        msg = (ui.red("DÉFAUT") + f" — mémoire pleine : on évince la page {ui.bold(str(step.victim))} "
               f"({why}) du cadre {step.frame_index}")
    line = head + msg
    if step.state_before and not step.hit and step.victim is not None:
        line += "\n" + " " * 8 + ui.dim(step.state_before)
    return line


def format_grid(res: ReplacementResult) -> str:
    """
    Tableau classique du cours :

        Réf      | 7  0  1  2  0 ...
        Cadre 0  | 7  7  7  2  2 ...
        Cadre 1  |    0  0  0  0 ...
        Défaut   | *  *  *  *    ...
    """
    w = max(2, max(len(str(r)) for r in res.refs)) + 1
    lines = ["Réf      │" + "".join(ui.pad(ui.bold(str(r)), w, ">") for r in res.refs)]
    lines.append("─────────┼" + "─" * (w * len(res.refs)))
    for f in range(res.nframes):
        row = ""
        for s in res.steps:
            p = s.frames[f]
            cell = "" if p is None else str(p)
            if not s.hit and s.frame_index == f:
                cell = ui.red(cell)
            row += ui.pad(cell, w, ">")
        lines.append(f"Cadre {f:<3}│" + row)
    lines.append("─────────┼" + "─" * (w * len(res.refs)))
    lines.append("Défaut   │" + "".join(ui.pad(ui.red("✗") if not s.hit else ui.green("✓"), w, ">")
                                         for s in res.steps))
    lines.append("Évincée  │" + "".join(ui.pad("" if s.victim is None else str(s.victim), w, ">")
                                         for s in res.steps))
    summary = (f"\n  {res.algorithm} avec {res.nframes} cadres : {ui.bold(str(res.faults))} défauts de page "
               f"sur {len(res.refs)} références (taux de défaut {res.fault_rate * 100:.1f} %, "
               f"taux de succès {res.hit_rate * 100:.1f} %)")
    return "\n".join(lines) + summary


def format_comparison(results: List[ReplacementResult]) -> str:
    best = min(r.faults for r in results)
    rows = []
    for r in results:
        f = str(r.faults)
        rows.append([r.algorithm, ui.green(f + " ★") if r.faults == best else f, r.hits,
                     f"{r.fault_rate * 100:.1f} %", r.replacements])
    return ui.table(["Algorithme", "Défauts", "Succès", "Taux défaut", "Remplacements"], rows,
                    aligns=["<", ">", ">", ">", ">"])


# ==========================================================================
# 2. MMU : traduction d'adresses avec table des pages + TLB
# ==========================================================================
@dataclass
class PageTableEntry:
    frame: Optional[int] = None
    valid: bool = False
    referenced: bool = False
    loads: int = 0  # nombre de fois où la page a été chargée


@dataclass
class Translation:
    """Trace détaillée d'une traduction d'adresse."""
    logical: int
    page: int
    offset: int
    tlb_hit: bool
    page_fault: bool
    frame: int
    physical: int
    victim: Optional[int] = None       # page évincée de la mémoire
    tlb_victim: Optional[int] = None   # entrée évincée de la TLB
    cost: float = 0.0                  # temps d'accès simulé (ns)


@dataclass
class TimingModel:
    """Paramètres temporels (en nanosecondes), valeurs typiques du cours."""
    tlb_time: float = 20.0          # ε : recherche dans la TLB
    mem_time: float = 100.0         # m : un accès mémoire
    fault_time: float = 8_000_000.0  # T_défaut : traitement d'un défaut de page (8 ms)


class MMU:
    """
    Unité de gestion mémoire d'UN processus.

        adresse logique = n° de page × taille_page + déplacement
        adresse physique = n° de cadre × taille_page + déplacement

    Coût d'un accès dans notre modèle :
        succès TLB                       : ε + m
        échec TLB, page présente         : ε + 2m        (table des pages + donnée)
        défaut de page                   : ε + 2m + T_défaut
    """

    def __init__(self, page_size: int = 1024, num_pages: int = 16, num_frames: int = 4,
                 tlb_size: int = 3, policy: str = "LRU", timing: Optional[TimingModel] = None):
        if page_size <= 0 or page_size & (page_size - 1):
            raise ValueError("La taille de page doit être une puissance de 2")
        if num_pages <= 0 or num_frames <= 0 or tlb_size < 0:
            raise ValueError("Paramètres de mémoire invalides")
        self.page_size = page_size
        self.num_pages = num_pages
        self.num_frames = num_frames
        self.tlb_size = tlb_size
        self.policy_name = policy.upper()
        self.policy = make_policy(policy)
        self.timing = timing or TimingModel()
        self.offset_bits = page_size.bit_length() - 1
        self.page_bits = max(1, (num_pages - 1).bit_length())

        self.page_table: List[PageTableEntry] = [PageTableEntry() for _ in range(num_pages)]
        self.frames: List[Optional[int]] = [None] * num_frames   # cadre -> page
        self.tlb: "OrderedDict[int, int]" = OrderedDict()        # page -> cadre (ordre LRU)
        self.history: List[Translation] = []
        self.clock = 0

    # ---- propriétés ---------------------------------------------------------
    @property
    def logical_size(self) -> int:
        return self.page_size * self.num_pages

    @property
    def physical_size(self) -> int:
        return self.page_size * self.num_frames

    def split(self, logical: int):
        """Découpe une adresse logique en (n° de page, déplacement)."""
        if not 0 <= logical < self.logical_size:
            raise ValueError(f"Adresse {logical} hors de l'espace logique [0, {self.logical_size - 1}]")
        return logical >> self.offset_bits, logical & (self.page_size - 1)

    def binary(self, logical: int) -> str:
        """Représentation binaire « page | déplacement » de l'adresse."""
        page, off = self.split(logical)
        return f"{page:0{self.page_bits}b} | {off:0{self.offset_bits}b}"

    # ---- cœur : traduction ---------------------------------------------------
    def translate(self, logical: int, future_pages: Sequence[int] = ()) -> Translation:
        """
        Traduit une adresse logique. `future_pages` (pages des accès suivants)
        n'est utilisé que par la politique OPTIMAL.
        """
        t = self.clock
        self.clock += 1
        page, offset = self.split(logical)
        tm = self.timing
        tlb_victim = victim = None

        # 1) recherche dans la TLB
        if page in self.tlb:
            frame = self.tlb[page]
            self.tlb.move_to_end(page)          # LRU de la TLB
            self.policy.accessed(page, t)
            self.page_table[page].referenced = True
            tr = Translation(logical, page, offset, True, False, frame,
                             frame * self.page_size + offset, cost=tm.tlb_time + tm.mem_time)
            self.history.append(tr)
            return tr

        # 2) échec TLB : consultation de la table des pages
        pte = self.page_table[page]
        fault = not pte.valid
        if fault:
            # 3) défaut de page : chercher un cadre libre ou une victime
            if None in self.frames:
                frame = self.frames.index(None)
            else:
                resident = [p for p in self.frames if p is not None]
                victim = self.policy.victim(resident, t, list(future_pages))
                frame = self.page_table[victim].frame
                self.page_table[victim] = PageTableEntry(loads=self.page_table[victim].loads)
                self.policy.evicted(victim)
                if victim in self.tlb:          # invalider l'entrée TLB de la victime
                    del self.tlb[victim]
            self.frames[frame] = page
            pte.frame, pte.valid = frame, True
            pte.loads += 1
            self.policy.loaded(page, t)
        else:
            frame = pte.frame
            self.policy.accessed(page, t)
        pte.referenced = True

        # 4) mise à jour de la TLB (remplacement LRU si pleine)
        if self.tlb_size > 0:
            if len(self.tlb) >= self.tlb_size:
                tlb_victim, _ = self.tlb.popitem(last=False)
            self.tlb[page] = frame

        cost = tm.tlb_time + 2 * tm.mem_time + (tm.fault_time if fault else 0)
        tr = Translation(logical, page, offset, False, fault, frame,
                         frame * self.page_size + offset, victim, tlb_victim, cost)
        self.history.append(tr)
        return tr

    def run(self, addresses: Sequence[int]) -> List[Translation]:
        """Traduit une suite d'adresses (fournit le futur à OPTIMAL)."""
        pages = [self.split(a)[0] for a in addresses]
        return [self.translate(a, pages[k + 1:]) for k, a in enumerate(addresses)]

    # ---- statistiques ---------------------------------------------------------
    def stats(self) -> dict:
        n = len(self.history)
        hits = sum(1 for h in self.history if h.tlb_hit)
        faults = sum(1 for h in self.history if h.page_fault)
        return {
            "accesses": n,
            "tlb_hits": hits,
            "tlb_misses": n - hits,
            "page_faults": faults,
            "tlb_hit_ratio": hits / n if n else 0.0,
            "fault_rate": faults / n if n else 0.0,
            "avg_time": sum(h.cost for h in self.history) / n if n else 0.0,
        }

    # ---- affichage ------------------------------------------------------------
    def describe(self) -> str:
        return (f"Taille de page = {self.page_size} octets ({self.offset_bits} bits de déplacement) | "
                f"espace logique = {self.num_pages} pages ({self.logical_size} o, "
                f"{self.page_bits + self.offset_bits} bits) | mémoire physique = {self.num_frames} cadres "
                f"({self.physical_size} o) | TLB = {self.tlb_size} entrées | remplacement = {self.policy_name}")

    def format_translation(self, tr: Translation) -> str:
        lines = [
            f"Adresse logique {ui.bold(str(tr.logical))} (0x{tr.logical:X})  =  "
            f"{ui.cyan(self.binary(tr.logical))}",
            f"   → page p = {tr.logical} div {self.page_size} = {ui.bold(str(tr.page))}, "
            f"déplacement d = {tr.logical} mod {self.page_size} = {ui.bold(str(tr.offset))}",
        ]
        if tr.tlb_hit:
            lines.append(f"   → TLB : {ui.green('SUCCÈS')} (page {tr.page} → cadre {tr.frame})")
        else:
            lines.append(f"   → TLB : {ui.yellow('ÉCHEC')} → consultation de la table des pages")
            if tr.page_fault:
                msg = f"   → {ui.red('DÉFAUT DE PAGE')} : page {tr.page} absente (bit valide = 0)"
                if tr.victim is not None:
                    msg += (f" ; mémoire pleine → {self.policy_name} évince la page "
                            f"{ui.bold(str(tr.victim))} du cadre {tr.frame}")
                else:
                    msg += f" ; chargement dans le cadre libre {tr.frame}"
                lines.append(msg)
            else:
                lines.append(f"   → table des pages : page {tr.page} présente dans le cadre {tr.frame}")
            if tr.tlb_victim is not None:
                lines.append(f"   → TLB pleine : l'entrée de la page {tr.tlb_victim} est remplacée")
        cost = ui.dim("[coût " + _ns(tr.cost, 0) + "]")
        lines.append(
            f"   → adresse physique = cadre × taille + d = {tr.frame} × {self.page_size} + {tr.offset} = "
            f"{ui.bold(ui.green(str(tr.physical)))} (0x{tr.physical:X})   {cost}")
        return "\n".join(lines)

    def format_tables(self) -> str:
        pt_rows = []
        for p, e in enumerate(self.page_table):
            if e.valid or e.loads:
                pt_rows.append([p, e.frame if e.valid else "—", "1" if e.valid else "0", e.loads])
        pt = ui.table(["Page", "Cadre", "Valide", "Chargements"], pt_rows or [["—", "—", "—", "—"]])
        tlb_rows = [[p, f] for p, f in self.tlb.items()] or [["(vide)", ""]]
        tlb = ui.table(["Page", "Cadre"], tlb_rows)
        mem_rows = [[f, "libre" if p is None else f"page {p}"] for f, p in enumerate(self.frames)]
        mem = ui.table(["Cadre", "Contenu"], mem_rows)
        return (ui.subtitle("Table des pages (pages déjà chargées)") + "\n" + pt +
                ui.subtitle("TLB (de la moins à la plus récemment utilisée)") + "\n" + tlb +
                ui.subtitle("Mémoire physique") + "\n" + mem)

    def format_stats(self) -> str:
        s = self.stats()
        tm = self.timing
        a, p = s["tlb_hit_ratio"], s["fault_rate"]
        miss_ok = 1 - a - p
        formula = eat_full(a, p, tm)
        c_hit = tm.tlb_time + tm.mem_time
        c_miss = tm.tlb_time + 2 * tm.mem_time
        c_fault = c_miss + tm.fault_time
        return "\n".join([
            f"  Accès : {s['accesses']}  |  succès TLB : {s['tlb_hits']}  |  échecs TLB : {s['tlb_misses']}  |  "
            f"défauts de page : {s['page_faults']}",
            f"  Taux de succès TLB α = {a:.3f}   |   taux de défaut p = {p:.3f}",
            "  Temps moyen mesuré sur la simulation : " + ui.bold(_ns(s["avg_time"])),
            "  Vérification : EAT = α(ε+m) + (1−α−p)(ε+2m) + p(ε+2m+T)",
            f"               = {a:.3f}×{_num(c_hit)} + {miss_ok:.3f}×{_num(c_miss)} + {p:.3f}×{_num(c_fault)}"
            f" = {_ns(formula)}",
            "  EAT hors défauts (formule TLB du cours, α mesuré) : "
            + _ns(eat_tlb(a, tm.tlb_time, tm.mem_time)),
        ])


def _num(x: float, nd: int = 0) -> str:
    """8000220 -> '8 000 220' (espace comme séparateur de milliers)."""
    return f"{x:,.{nd}f}".replace(",", " ")


def _ns(x: float, nd: int = 1) -> str:
    """12345.6 -> '12 345.6 ns'."""
    return _num(x, nd) + " ns"


def demo_addresses(mmu: MMU, seed: int = 7) -> List[int]:
    """Adresses de démonstration construites à partir de la chaîne du cours (localité)."""
    rng = random.Random(seed)
    pages = [7, 0, 1, 2, 0, 3, 0, 4, 2, 3, 0, 3, 2, 1, 2, 0, 1, 7, 0, 1]
    return [(p % mmu.num_pages) * mmu.page_size + rng.randrange(mmu.page_size) for p in pages]


# ==========================================================================
# 3. EAT — Effective Access Time
# ==========================================================================
def eat_tlb(alpha: float, tlb_time: float, mem_time: float) -> float:
    """EAT = α(ε + m) + (1 − α)(ε + 2m)   (pas de défaut de page)."""
    return alpha * (tlb_time + mem_time) + (1 - alpha) * (tlb_time + 2 * mem_time)


def eat_tlb_hidden(alpha: float, tlb_time: float, mem_time: float) -> float:
    """Variante où la recherche TLB est parallèle à l'accès : EAT = α·m + (1−α)·2m (+ε ignoré)."""
    return alpha * mem_time + (1 - alpha) * 2 * mem_time


def eat_paging(p: float, mem_time: float, fault_time: float) -> float:
    """EAT = (1 − p)·m + p·T_défaut   (pagination à la demande, sans TLB)."""
    return (1 - p) * mem_time + p * fault_time


def eat_full(alpha: float, p: float, tm: TimingModel) -> float:
    """Modèle complet utilisé par la MMU simulée (α et p = fractions de TOUS les accès)."""
    e, m, t = tm.tlb_time, tm.mem_time, tm.fault_time
    return alpha * (e + m) + (1 - alpha - p) * (e + 2 * m) + p * (e + 2 * m + t)


def max_fault_rate(mem_time: float, fault_time: float, max_slowdown: float) -> float:
    """
    Taux de défaut p maximal pour que EAT reste < m × (1 + max_slowdown).
    Exemple du cours : m = 200 ns, T = 8 ms, ralentissement < 10 %  →  p < 2,5 × 10⁻⁶.
    """
    return (mem_time * max_slowdown) / (fault_time - mem_time)
