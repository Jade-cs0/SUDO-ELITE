"""
filesystem.py — BONUS : mini système de fichiers à base d'inodes.

Le « disque » est un simple fichier binaire (par défaut `disk.img`) découpé en
blocs de taille fixe. Toutes les lectures/écritures passent par read_block() et
write_block(), exactement comme un pilote de disque.

Organisation du disque (exemple : 256 blocs de 512 octets = 128 Kio)
------------------------------------------------------------------
    bloc 0            superbloc       (magic, géométrie, emplacement des zones)
    bloc 1            bitmap des blocs (1 bit par bloc : 1 = occupé)
    blocs 2 .. 5      table des inodes (32 inodes × 64 octets)
    blocs 6 .. 255    zone de données

Inode (64 octets, format struct '<BBHIII10II4x')
------------------------------------------------
    type (0 = libre, 1 = fichier, 2 = répertoire) | nlinks | réservé
    taille (octets) | date de création | date de modification
    10 pointeurs DIRECTS vers des blocs de données
    1 pointeur INDIRECT SIMPLE (bloc contenant 128 numéros de blocs)
    → taille max d'un fichier = (10 + 128) × 512 = 70 656 octets

Répertoire
----------
Un seul niveau : le répertoire racine est l'inode 0. Ses blocs de données
contiennent des entrées de 32 octets : n° d'inode (4 o) + nom (28 o, UTF-8).
Une entrée dont le n° d'inode vaut 0 est libre (l'inode 0 est la racine elle-même).

Allocation : indexée (via l'inode), blocs choisis par « first fit » dans la bitmap,
donc pas forcément contigus — c'est tout l'intérêt de l'inode.
"""

from __future__ import annotations

import os
import struct
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from . import ui

MAGIC = b"ESINOSFS"
SUPER_FMT = "<8sIIIIIIII"           # magic + 8 entiers
INODE_FMT = "<BBHIII10II4x"         # 64 octets
INODE_SIZE = struct.calcsize(INODE_FMT)
DIRENT_FMT = "<I28s"                # 32 octets
DIRENT_SIZE = struct.calcsize(DIRENT_FMT)
NAME_MAX = 28
N_DIRECT = 10
NULL = 0                            # pointeur de bloc nul (le bloc 0 = superbloc, jamais une donnée)
ROOT = 0                            # inode de la racine

T_FREE, T_FILE, T_DIR = 0, 1, 2
TYPE_NAME = {T_FREE: "libre", T_FILE: "fichier", T_DIR: "répertoire"}


class FSError(Exception):
    """Erreur du système de fichiers (fichier absent, disque plein, ...)."""


# ==========================================================================
# Structures
# ==========================================================================
@dataclass
class SuperBlock:
    block_size: int
    total_blocks: int
    inode_count: int
    bitmap_start: int
    bitmap_blocks: int
    inode_start: int
    inode_blocks: int
    data_start: int

    def pack(self) -> bytes:
        return struct.pack(SUPER_FMT, MAGIC, self.block_size, self.total_blocks, self.inode_count,
                           self.bitmap_start, self.bitmap_blocks, self.inode_start,
                           self.inode_blocks, self.data_start)

    @classmethod
    def unpack(cls, raw: bytes) -> "SuperBlock":
        if len(raw) < struct.calcsize(SUPER_FMT):
            raise FSError("Disque vide ou tronqué. Formatez-le d'abord.")
        magic, *vals = struct.unpack_from(SUPER_FMT, raw)
        if magic != MAGIC:
            raise FSError("Ce fichier n'est pas un disque esinos (magic invalide). Formatez-le d'abord.")
        return cls(*vals)


@dataclass
class Inode:
    number: int
    type: int = T_FREE
    nlinks: int = 0
    size: int = 0
    ctime: int = 0
    mtime: int = 0
    direct: List[int] = field(default_factory=lambda: [NULL] * N_DIRECT)
    indirect: int = NULL

    def pack(self) -> bytes:
        return struct.pack(INODE_FMT, self.type, self.nlinks, 0, self.size,
                           self.ctime, self.mtime, *self.direct, self.indirect)

    @classmethod
    def unpack(cls, number: int, raw: bytes) -> "Inode":
        v = struct.unpack(INODE_FMT, raw)
        return cls(number, v[0], v[1], v[3], v[4], v[5], list(v[6:6 + N_DIRECT]), v[6 + N_DIRECT])

    @property
    def used(self) -> bool:
        return self.type != T_FREE


@dataclass
class DirEntry:
    inode: int
    name: str


# ==========================================================================
# Formatage
# ==========================================================================
def format_disk(path: str, total_blocks: int = 256, block_size: int = 512, inode_count: int = 32) -> "FileSystem":
    """
    Crée (ou écrase) un disque vierge : superbloc, bitmap, table d'inodes,
    puis le répertoire racine (inode 0).
    """
    if block_size < 128 or block_size & (block_size - 1):
        raise FSError("La taille de bloc doit être une puissance de 2 >= 128")
    bitmap_blocks = -(-total_blocks // (8 * block_size))
    inode_blocks = -(-inode_count * INODE_SIZE // block_size)
    data_start = 1 + bitmap_blocks + inode_blocks
    if data_start + 2 > total_blocks:
        raise FSError("Disque trop petit pour cette configuration")

    sb = SuperBlock(block_size, total_blocks, inode_count, 1, bitmap_blocks,
                    1 + bitmap_blocks, inode_blocks, data_start)
    with open(path, "wb") as f:
        f.truncate(total_blocks * block_size)          # disque rempli de zéros
        f.seek(0)
        f.write(sb.pack().ljust(block_size, b"\0"))

    fs = FileSystem(path)
    for b in range(data_start):                       # zones système marquées occupées
        fs._set_bit(b, True)
    now = int(time.time())
    fs._write_inode(Inode(ROOT, T_DIR, 2, 0, now, now))
    fs.reset_io()
    return fs


# ==========================================================================
# Système de fichiers monté
# ==========================================================================
class FileSystem:
    def __init__(self, path: str):
        if not os.path.exists(path):
            raise FSError(f"Disque introuvable : {path}")
        self.path = path
        with open(path, "rb") as f:
            self.sb = SuperBlock.unpack(f.read(512))
        self.reads = 0
        self.writes = 0

    # ---------------------------------------------------------------------
    # Accès bas niveau aux blocs (le « pilote de disque »)
    # ---------------------------------------------------------------------
    def read_block(self, n: int) -> bytes:
        if not 0 <= n < self.sb.total_blocks:
            raise FSError(f"Bloc {n} hors du disque")
        with open(self.path, "rb") as f:
            f.seek(n * self.sb.block_size)
            data = f.read(self.sb.block_size)
        self.reads += 1
        return data

    def write_block(self, n: int, data: bytes) -> None:
        if not 0 <= n < self.sb.total_blocks:
            raise FSError(f"Bloc {n} hors du disque")
        if len(data) > self.sb.block_size:
            raise FSError("Données plus grandes qu'un bloc")
        with open(self.path, "r+b") as f:
            f.seek(n * self.sb.block_size)
            f.write(data.ljust(self.sb.block_size, b"\0"))
        self.writes += 1

    def reset_io(self) -> None:
        self.reads = self.writes = 0

    # ---------------------------------------------------------------------
    # Bitmap des blocs
    # ---------------------------------------------------------------------
    def _bitmap(self) -> bytearray:
        raw = b"".join(self.read_block(self.sb.bitmap_start + i) for i in range(self.sb.bitmap_blocks))
        return bytearray(raw)

    def _save_bitmap(self, bm: bytearray) -> None:
        bs = self.sb.block_size
        for i in range(self.sb.bitmap_blocks):
            self.write_block(self.sb.bitmap_start + i, bytes(bm[i * bs:(i + 1) * bs]))

    def _set_bit(self, block: int, used: bool) -> None:
        bm = self._bitmap()
        if used:
            bm[block // 8] |= 1 << (block % 8)
        else:
            bm[block // 8] &= ~(1 << (block % 8)) & 0xFF
        self._save_bitmap(bm)

    @staticmethod
    def _bit(bm: bytearray, block: int) -> bool:
        return bool(bm[block // 8] & (1 << (block % 8)))

    def block_used(self, block: int) -> bool:
        return self._bit(self._bitmap(), block)

    def free_blocks(self) -> int:
        bm = self._bitmap()
        return sum(1 for b in range(self.sb.total_blocks) if not self._bit(bm, b))

    def _alloc_blocks(self, n: int) -> List[int]:
        """Alloue `n` blocs de données (first fit) ; tout ou rien."""
        if n == 0:
            return []
        bm = self._bitmap()
        found = []
        for b in range(self.sb.data_start, self.sb.total_blocks):
            if not self._bit(bm, b):
                found.append(b)
                if len(found) == n:
                    break
        if len(found) < n:
            raise FSError(f"Disque plein : {n} blocs demandés, {len(found)} libres")
        for b in found:
            bm[b // 8] |= 1 << (b % 8)
        self._save_bitmap(bm)
        for b in found:                                # on efface les anciens contenus
            self.write_block(b, b"")
        return found

    def _free_blocks(self, blocks: List[int]) -> None:
        if not blocks:
            return
        bm = self._bitmap()
        for b in blocks:
            bm[b // 8] &= ~(1 << (b % 8)) & 0xFF
        self._save_bitmap(bm)

    # ---------------------------------------------------------------------
    # Table des inodes
    # ---------------------------------------------------------------------
    def _inode_pos(self, n: int) -> Tuple[int, int]:
        per_block = self.sb.block_size // INODE_SIZE
        return self.sb.inode_start + n // per_block, (n % per_block) * INODE_SIZE

    def read_inode(self, n: int) -> Inode:
        if not 0 <= n < self.sb.inode_count:
            raise FSError(f"Inode {n} inexistant")
        blk, off = self._inode_pos(n)
        return Inode.unpack(n, self.read_block(blk)[off:off + INODE_SIZE])

    def _write_inode(self, ino: Inode) -> None:
        blk, off = self._inode_pos(ino.number)
        raw = bytearray(self.read_block(blk))
        raw[off:off + INODE_SIZE] = ino.pack()
        self.write_block(blk, bytes(raw))

    def _alloc_inode(self, typ: int) -> Inode:
        for n in range(1, self.sb.inode_count):
            ino = self.read_inode(n)
            if not ino.used:
                now = int(time.time())
                return Inode(n, typ, 1, 0, now, now)
        raise FSError("Plus d'inode libre (nombre maximal de fichiers atteint)")

    def inodes(self) -> List[Inode]:
        """Tous les inodes utilisés (table d'inodes)."""
        return [i for i in (self.read_inode(n) for n in range(self.sb.inode_count)) if i.used]

    # ---------------------------------------------------------------------
    # Blocs d'un inode (directs + indirect simple)
    # ---------------------------------------------------------------------
    @property
    def ptrs_per_block(self) -> int:
        return self.sb.block_size // 4

    @property
    def max_file_size(self) -> int:
        return (N_DIRECT + self.ptrs_per_block) * self.sb.block_size

    def data_blocks(self, ino: Inode) -> List[int]:
        """Liste ordonnée des blocs de DONNÉES d'un inode."""
        blocks = [b for b in ino.direct if b != NULL]
        if ino.indirect != NULL:
            raw = self.read_block(ino.indirect)
            ptrs = struct.unpack(f"<{self.ptrs_per_block}I", raw)
            blocks += [b for b in ptrs if b != NULL]
        return blocks

    def _all_blocks(self, ino: Inode) -> List[int]:
        """Blocs de données + bloc d'indirection (tout ce qu'il faut libérer)."""
        blocks = self.data_blocks(ino)
        if ino.indirect != NULL:
            blocks.append(ino.indirect)
        return blocks

    def _store(self, ino: Inode, data: bytes) -> None:
        """Écrit `data` dans des blocs neufs et met à jour les pointeurs de l'inode."""
        bs = self.sb.block_size
        if len(data) > self.max_file_size:
            raise FSError(f"Fichier trop gros ({len(data)} o > {self.max_file_size} o max)")
        nblocks = -(-len(data) // bs)
        need_indirect = nblocks > N_DIRECT
        if nblocks + need_indirect > self.free_blocks():
            raise FSError(f"Disque plein : {nblocks + need_indirect} blocs nécessaires, "
                          f"{self.free_blocks()} libres")
        blocks = self._alloc_blocks(nblocks)
        for k, b in enumerate(blocks):
            self.write_block(b, data[k * bs:(k + 1) * bs])
        ino.direct = (blocks[:N_DIRECT] + [NULL] * N_DIRECT)[:N_DIRECT]
        ino.indirect = NULL
        if need_indirect:
            ino.indirect = self._alloc_blocks(1)[0]
            rest = blocks[N_DIRECT:]
            ptrs = rest + [NULL] * (self.ptrs_per_block - len(rest))
            self.write_block(ino.indirect, struct.pack(f"<{self.ptrs_per_block}I", *ptrs))
        ino.size = len(data)
        ino.mtime = int(time.time())

    def _load(self, ino: Inode) -> bytes:
        data = b"".join(self.read_block(b) for b in self.data_blocks(ino))
        return data[:ino.size]

    # ---------------------------------------------------------------------
    # Répertoire racine
    # ---------------------------------------------------------------------
    def _dir_entries(self) -> List[Tuple[int, int, DirEntry]]:
        """[(bloc, position, entrée)] pour toutes les entrées OCCUPÉES de la racine."""
        root = self.read_inode(ROOT)
        out = []
        for b in self.data_blocks(root):
            raw = self.read_block(b)
            for off in range(0, self.sb.block_size, DIRENT_SIZE):
                n, name = struct.unpack_from(DIRENT_FMT, raw, off)
                if n != 0:
                    out.append((b, off, DirEntry(n, name.rstrip(b"\0").decode("utf-8"))))
        return out

    def _lookup(self, name: str) -> Optional[Tuple[int, int, DirEntry]]:
        for b, off, e in self._dir_entries():
            if e.name == name:
                return b, off, e
        return None

    def _add_entry(self, name: str, inode: int) -> None:
        root = self.read_inode(ROOT)
        packed = struct.pack(DIRENT_FMT, inode, name.encode("utf-8"))
        for b in self.data_blocks(root):                    # 1) une entrée libre ?
            raw = bytearray(self.read_block(b))
            for off in range(0, self.sb.block_size, DIRENT_SIZE):
                if struct.unpack_from("<I", raw, off)[0] == 0:
                    raw[off:off + DIRENT_SIZE] = packed
                    self.write_block(b, bytes(raw))
                    root.mtime = int(time.time())
                    self._write_inode(root)
                    return
        # 2) sinon : on agrandit le répertoire d'un bloc
        if NULL not in root.direct:
            raise FSError("Répertoire racine plein")
        b = self._alloc_blocks(1)[0]
        self.write_block(b, packed)
        root.direct[root.direct.index(NULL)] = b
        root.size = len(self.data_blocks(root)) * self.sb.block_size   # taille d'un répertoire = blocs alloués
        root.mtime = int(time.time())
        self._write_inode(root)

    def _remove_entry(self, block: int, off: int) -> None:
        raw = bytearray(self.read_block(block))
        raw[off:off + DIRENT_SIZE] = b"\0" * DIRENT_SIZE
        self.write_block(block, bytes(raw))
        root = self.read_inode(ROOT)
        root.mtime = int(time.time())
        self._write_inode(root)

    @staticmethod
    def _check_name(name: str) -> None:
        if not name or "/" in name or "\0" in name:
            raise FSError("Nom de fichier invalide")
        if len(name.encode("utf-8")) > NAME_MAX:
            raise FSError(f"Nom trop long (max {NAME_MAX} octets)")

    # ---------------------------------------------------------------------
    # API publique : créer / lire / écrire / supprimer / lister
    # ---------------------------------------------------------------------
    def create(self, name: str, data: bytes = b"") -> Inode:
        """Crée un fichier `name` contenant `data`. Erreur s'il existe déjà."""
        self._check_name(name)
        if self._lookup(name):
            raise FSError(f"Le fichier « {name} » existe déjà")
        ino = self._alloc_inode(T_FILE)
        self._store(ino, data)
        self._write_inode(ino)
        try:
            self._add_entry(name, ino.number)
        except FSError:                       # annulation propre si le répertoire est plein
            self._free_blocks(self._all_blocks(ino))
            self._write_inode(Inode(ino.number))
            raise
        return ino

    def read(self, name: str) -> bytes:
        found = self._lookup(name)
        if not found:
            raise FSError(f"Fichier « {name} » introuvable")
        return self._load(self.read_inode(found[2].inode))

    def write(self, name: str, data: bytes, append: bool = False) -> Inode:
        """Remplace (ou complète si append=True) le contenu d'un fichier existant."""
        found = self._lookup(name)
        if not found:
            raise FSError(f"Fichier « {name} » introuvable")
        ino = self.read_inode(found[2].inode)
        if append:
            data = self._load(ino) + data
        old = self._all_blocks(ino)
        self._free_blocks(old)
        try:
            self._store(ino, data)
        except FSError:
            # restauration : on ré-occupe les anciens blocs, l'inode n'a pas changé
            bm = self._bitmap()
            for b in old:
                bm[b // 8] |= 1 << (b % 8)
            self._save_bitmap(bm)
            raise
        self._write_inode(ino)
        return ino

    def delete(self, name: str) -> Inode:
        """Supprime le fichier : libère ses blocs, son inode et son entrée de répertoire."""
        found = self._lookup(name)
        if not found:
            raise FSError(f"Fichier « {name} » introuvable")
        block, off, entry = found
        ino = self.read_inode(entry.inode)
        self._free_blocks(self._all_blocks(ino))
        self._write_inode(Inode(ino.number))   # inode remis à zéro = libre
        self._remove_entry(block, off)
        return ino

    def rename(self, old: str, new: str) -> None:
        self._check_name(new)
        found = self._lookup(old)
        if not found:
            raise FSError(f"Fichier « {old} » introuvable")
        if self._lookup(new):
            raise FSError(f"Le fichier « {new} » existe déjà")
        block, off, entry = found
        raw = bytearray(self.read_block(block))
        raw[off:off + DIRENT_SIZE] = struct.pack(DIRENT_FMT, entry.inode, new.encode("utf-8"))
        self.write_block(block, bytes(raw))

    def listdir(self) -> List[Tuple[str, Inode]]:
        return [(e.name, self.read_inode(e.inode)) for _, _, e in self._dir_entries()]

    def stat(self, name: str) -> Inode:
        found = self._lookup(name)
        if not found:
            raise FSError(f"Fichier « {name} » introuvable")
        return self.read_inode(found[2].inode)

    def exists(self, name: str) -> bool:
        return self._lookup(name) is not None

    # ---------------------------------------------------------------------
    # Vérification de cohérence (mini fsck)
    # ---------------------------------------------------------------------
    def check(self) -> List[str]:
        """Retourne la liste des incohérences (vide si le disque est sain)."""
        problems = []
        bm = self._bitmap()
        owner = {}
        for b in range(self.sb.data_start):
            owner[b] = "système"
        for ino in self.inodes():
            for b in self._all_blocks(ino):
                if b in owner:
                    problems.append(f"bloc {b} partagé entre {owner[b]} et inode {ino.number}")
                owner[b] = f"inode {ino.number}"
        for b in range(self.sb.total_blocks):
            used = self._bit(bm, b)
            if used and b not in owner:
                problems.append(f"bloc {b} marqué occupé mais référencé par personne (fuite)")
            if not used and b in owner:
                problems.append(f"bloc {b} utilisé par {owner[b]} mais marqué libre")
        names = [e.name for _, _, e in self._dir_entries()]
        refs = {e.inode for _, _, e in self._dir_entries()}
        for ino in self.inodes():
            if ino.number != ROOT and ino.number not in refs:
                problems.append(f"inode {ino.number} orphelin (aucune entrée de répertoire)")
        if len(names) != len(set(names)):
            problems.append("noms en double dans le répertoire")
        return problems

    # ---------------------------------------------------------------------
    # Affichage
    # ---------------------------------------------------------------------
    def format_info(self) -> str:
        sb = self.sb
        used_inodes = len(self.inodes())
        free = self.free_blocks()
        return "\n".join([
            f"  Disque : {self.path}  ({sb.total_blocks} blocs × {sb.block_size} o = "
            f"{sb.total_blocks * sb.block_size // 1024} Kio)",
            f"  Zones  : superbloc [0] | bitmap [{sb.bitmap_start}..{sb.bitmap_start + sb.bitmap_blocks - 1}] | "
            f"inodes [{sb.inode_start}..{sb.inode_start + sb.inode_blocks - 1}] | "
            f"données [{sb.data_start}..{sb.total_blocks - 1}]",
            f"  Blocs libres : {free}/{sb.total_blocks - sb.data_start} blocs de données "
            f"({free * sb.block_size} o)   |   Inodes utilisés : {used_inodes}/{sb.inode_count}",
            f"  Taille max d'un fichier : {N_DIRECT} directs + {self.ptrs_per_block} indirects = "
            f"{self.max_file_size} o",
        ])

    def format_listing(self) -> str:
        rows = []
        for name, ino in self.listdir():
            blocks = self.data_blocks(ino)
            rows.append([name, ino.number, ino.size, len(blocks),
                         time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(ino.mtime))])
        if not rows:
            return "  (répertoire vide)"
        return ui.table(["Nom", "Inode", "Taille (o)", "Blocs", "Modifié le"], rows)

    def format_inode_table(self) -> str:
        names = {e.inode: e.name for _, _, e in self._dir_entries()}
        names[ROOT] = "/ (racine)"
        rows = []
        for ino in self.inodes():
            direct = [str(b) for b in ino.direct if b != NULL]
            rows.append([
                ino.number, TYPE_NAME[ino.type], names.get(ino.number, "?"), ino.size,
                ",".join(direct) if direct else "—",
                ino.indirect if ino.indirect != NULL else "—",
            ])
        return ui.table(["Inode", "Type", "Nom", "Taille", "Blocs directs", "Indirect"], rows,
                        aligns=[">", "<", "<", ">", "<", ">"])

    def format_inode(self, name: str) -> str:
        ino = self.stat(name)
        blocks = self.data_blocks(ino)
        lines = [
            f"  Inode n° {ino.number} — {TYPE_NAME[ino.type]} « {name} »",
            f"  Taille : {ino.size} octets  |  liens : {ino.nlinks}",
            f"  Créé le    : {time.strftime('%d/%m/%Y %H:%M:%S', time.localtime(ino.ctime))}",
            f"  Modifié le : {time.strftime('%d/%m/%Y %H:%M:%S', time.localtime(ino.mtime))}",
            "  Pointeurs directs : " + " ".join(f"[{k}]={b}" if b != NULL else f"[{k}]=∅"
                                                for k, b in enumerate(ino.direct)),
            f"  Pointeur indirect : {ino.indirect if ino.indirect != NULL else '∅'}",
            f"  Blocs de données  : {blocks if blocks else 'aucun'}",
        ]
        return "\n".join(lines)

    def format_block_map(self, width: int = 64) -> str:
        """
        Carte du disque, un caractère par bloc :
            S superbloc   B bitmap   I inodes   R répertoire racine
            # données d'un fichier   > bloc d'indirection   . libre
        """
        sb = self.sb
        kind = {0: "S"}
        for b in range(sb.bitmap_start, sb.bitmap_start + sb.bitmap_blocks):
            kind[b] = "B"
        for b in range(sb.inode_start, sb.inode_start + sb.inode_blocks):
            kind[b] = "I"
        for ino in self.inodes():
            for b in self.data_blocks(ino):
                kind[b] = "R" if ino.number == ROOT else "#"
            if ino.indirect != NULL:
                kind[ino.indirect] = ">"
        bm = self._bitmap()
        color = {"S": ui.magenta, "B": ui.magenta, "I": ui.blue, "R": ui.yellow,
                 "#": ui.green, ">": ui.cyan, ".": ui.dim, "?": ui.red}
        lines = []
        for start in range(0, sb.total_blocks, width):
            row = ""
            for b in range(start, min(start + width, sb.total_blocks)):
                k = kind.get(b, "?" if self._bit(bm, b) else ".")
                row += color[k](k)
            lines.append(f"  {start:>4} │ {row}")
        legend = ("  Légende : S superbloc · B bitmap · I table d'inodes · R répertoire racine · "
                  "# données · > bloc indirect · . libre")
        return "\n".join(lines) + "\n" + legend
