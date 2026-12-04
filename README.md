# esinos — Noyau de système d'exploitation simulé

> Projet 4 — Systèmes d'Exploitation · ESIN (UIR) · Pr. Ilias Tougui
> Difficulté : *Advanced* · Langage : **Python 3** (bibliothèque standard uniquement)

`esinos` simule **en espace utilisateur** trois briques d'un noyau :

| Jalon | Module | Contenu |
|---|---|---|
| 1. Ordonnanceur | `code/esinos/scheduler.py` | FCFS, SJF, SRTF (SJF préemptif), Round Robin, Priorité (non préemptive et préemptive) · diagramme de Gantt · temps d'attente / de séjour / de réponse moyens · commutations de contexte |
| 2. Gestionnaire mémoire | `code/esinos/memory.py` | Pagination à la demande · traduction logique → physique · table des pages · TLB (LRU) · remplacement FIFO / LRU / Optimal **pas à pas** · anomalie de Belady · EAT |
| 3. Bonus : fichiers | `code/esinos/filesystem.py` | Système de fichiers à **inodes** sur un fichier-disque (`disk.img`) : superbloc, bitmap, table d'inodes, 10 pointeurs directs + 1 indirect · créer / lire / écrire / supprimer / renommer · `fsck` |
| 4. Menu + rapport | `code/esinos/menu.py`, `code/main.py`, `report.pdf` | Menu interactif intégré, mode démo de soutenance, rapport |

---

## 1. Prérequis

- **Python 3.8 ou plus récent** (testé avec Python 3.13), sous Windows, Linux ou macOS.
- Aucune dépendance obligatoire.
- *Optionnel* : `matplotlib` pour exporter les diagrammes de Gantt en PNG (`pip install matplotlib`).

## 2. Lancement

```bash
cd code/esinos
python main.py                         # menu interactif
python main.py --demo                  # démo de soutenance (Entrée entre chaque étape)
python main.py --demo --no-pause       # démo d'une traite
python main.py --demo --section mem    # une seule partie : sched | mem | fs
python main.py --no-color              # sans couleurs (vieux terminal Windows)
python main.py --disk mon_disque.img   # autre fichier-disque pour le système de fichiers
```

> Sous Windows, utilisez de préférence **Windows Terminal** ou le terminal de VS Code pour
> les couleurs et les caractères de dessin (┌─┐). Sinon, ajoutez `--no-color`.

## 3. Menu

```
Menu principal
  1. Ordonnanceur de processus
  2. Gestionnaire mémoire
  3. Système de fichiers (bonus)
  4. Démonstration complète (soutenance)
  5. À propos
  0. Quitter
```

**Ordonnanceur** — charger le jeu d'exemple, saisir des processus au clavier, charger un CSV,
générer aléatoirement ; lancer un algorithme ; afficher les Gantt FCFS / SJF / RR ; comparer
tous les algorithmes ; exporter en PNG.

**Mémoire** — choisir la chaîne de références et le nombre de cadres ; remplacement **pas à pas**
(Entrée = référence suivante, `f` = aller à la fin) ; comparaison FIFO / LRU / Optimal ;
anomalie de Belady ; traduction d'adresses saisies (décimal ou `0x…`) ; simulation MMU complète
avec EAT mesuré ; calculateur EAT ; configuration de la MMU (taille de page, cadres, TLB, temps).

**Système de fichiers** — `ls`, créer, importer un vrai fichier, `cat`, écrire / ajouter,
`rm`, `mv`, table des inodes, `stat`, carte des blocs, `fsck`, formater.

## 4. Exemple de sortie

```
▸ Diagramme de Gantt — RR (q=2)
┌────────┬────────┬────────┬────┬────────┬────────┬────────┬────────┬────────┬────┬────┐
│   P1   │   P2   │   P1   │ P3 │   P2   │   P4   │   P5   │   P1   │   P4   │ P5 │ P1 │
└────────┴────────┴────────┴────┴────────┴────────┴────────┴────────┴────────┴────┴────┘
0        2        4        6    7        9        11       13       15       17   18   19

t=3   réf   2  [  2   0   1 ]  DÉFAUT — mémoire pleine : on évince la page 7 (la plus anciennement chargée) du cadre 0
        file FIFO (plus ancienne → plus récente) : [7, 0, 1]
```

## 5. Conventions de simulation

- Temps discret, en unités de temps (u.t.). Les coûts mémoire sont en nanosecondes.
- **Priorité** : plus le nombre est petit, plus la priorité est haute (1 > 2 > 3…).
- **Égalités** : départage par instant d'arrivée, puis par ordre de saisie.
- **Préemption** (SRTF, priorité préemptive) : uniquement si le nouveau processus est
  *strictement* meilleur.
- **Round Robin** : à la fin d'un quantum, les processus arrivés entre-temps entrent dans la
  file *avant* le processus préempté.
- Métriques : séjour = fin − arrivée ; attente = séjour − burst ; réponse = 1er accès − arrivée.
- **Placement des pages** : premier cadre libre ; sinon, la page prend le cadre de la victime.
- **Optimal** : à égalité (pages jamais réutilisées), la plus anciennement chargée est évincée.
- **Coût d'un accès** : succès TLB = ε + m ; échec TLB = ε + 2m ; défaut de page = ε + 2m + T
  (par défaut ε = 20 ns, m = 100 ns, T = 8 ms).

## 6. Fichier de processus (CSV)

```csv
pid,arrivee,duree,priorite
P1,0,7,3
P2,2,4,1
```

La ligne d'en-tête et les lignes commençant par `#` sont ignorées ; la priorité est facultative.
Exemples fournis : `exemples/processus.csv`, `exemples/processus_cours.csv`.

## 7. Structure du projet

```
  code/
│  ├── main.py                  point d'entrée (menu, --demo, options)
│  ├── esinos/
│      ├── __init__.py
│      ├── scheduler.py         jalon 1 : ordonnanceur + Gantt
│      ├── memory.py            jalon 2 : pagination, MMU, TLB, FIFO/LRU/Optimal, EAT
│      ├── filesystem.py        jalon 3 (bonus) : système de fichiers à inodes
│      ├── menu.py              jalon 4 : menu intégré + démo de soutenance
│      └── ui.py                affichage (couleurs, tableaux)
├── tests/                   42 tests unitaires (unittest)
├── exemples/                fichiers CSV de processus
├── rapport/                 script qui régénère les figures et report.pdf
├── report.pdf               rapport du projet
├── DEMO.md                  déroulé de la vidéo / soutenance
└── README.md
```

## 8. Tests

```bash
python -m unittest discover -s tests -v
```

Les tests vérifient les **valeurs du cours** (FCFS : attente moyenne 17 ; SJF : 7 ; SRTF : 6,5 ;
RR q=4 : 5,67 ; Priorité : 8,2 ; FIFO/LRU/Optimal : 15/12/9 défauts ; Belady : 9 → 10), des
**invariants** sur 200 jeux aléatoires (chaque processus reçoit exactement son burst, SRTF
minimise l'attente moyenne, Optimal ≤ LRU et FIFO, cohérence TLB ↔ table des pages) et
300 opérations aléatoires sur le système de fichiers suivies d'un `fsck`.

## 9. Limites connues

- Un seul processus par MMU (pas d'identifiant d'espace d'adressage dans la TLB).
- Répertoire racine unique (pas de sous-répertoires) ; pas de droits d'accès.
- Ordonnancement mono-processeur, sans E/S bloquantes.

## Auteur

Nabil — Projet 4 « esinos », module Systèmes d'Exploitation, ESIN / UIR.
