Projet 4 (Advanced) — Systèmes d'Exploitation, ESIN / Université Internationale de Rabat.
Encadrant : Pr. Ilias Tougui.

**Groupe :** Mohammed Jad Rachidi, Hanan Samia, Assanhaji Mayssoune
**Groupe de TP :** [B]

## Description

esinos simule en espace utilisateur les trois missions d'un système d'exploitation :
partager le processeur, gérer la mémoire, organiser le stockage.
Il est écrit en **Python 3 avec la bibliothèque standard uniquement** : rien à installer.

| Jalon | Contenu | Module |
|---|---|---|
| 1. Ordonnanceur | FCFS, SJF, SRTF, Round Robin, Priorité (non préemptive et préemptive) ; diagramme de Gantt en texte ; temps d'attente, de séjour et de réponse moyens ; commutations de contexte | `scheduler.py` |
| 2. Mémoire | pagination, traduction adresse logique → physique, table des pages, TLB, défauts de page, remplacement FIFO / LRU / Optimal pas à pas, anomalie de Belady, temps d'accès effectif (EAT) | `memory.py` |
| 3. Bonus : fichiers | disque simulé dans un fichier, superbloc, bitmap, table d'inodes, pointeurs directs et indirect ; créer / lire / écrire / supprimer / renommer ; vérification de cohérence (fsck) | `filesystem.py` |
| 4. Menu + rapport | menu interactif, mode démonstration, rapport (`report.pdf`) | `menu.py`, `main.py` |

## Prérequis

- Python 3.10 ou plus récent : https://www.python.org/downloads/
  (sous Windows, cocher **« Add Python to PATH »** pendant l'installation)
- Optionnel : `matplotlib` (`pip install matplotlib`) pour exporter les Gantt en image PNG.

Vérifier l'installation :

```bash
python --version        # Linux / macOS : python3 --version
```

## Exécution

```bash
git clone https://github.com/Jade-cs0/SUDO-ELITE.git
cd SUDO-ELITE/code
python main.py
```

Sous Linux / macOS, remplacer `python` par `python3`. Sous Windows, si `python` n'est pas reconnu, essayer `py main.py`.

> Il faut lancer **`main.py`**, depuis le dossier `code/`. Les autres fichiers sont des modules : les lancer directement provoque une erreur d'import.

### Options

```bash
python main.py                          # menu interactif
python main.py --demo                   # démonstration de soutenance (Entrée entre chaque étape)
python main.py --demo --no-pause        # démonstration d'une traite
python main.py --demo --section mem     # une seule partie : sched | mem | fs
python main.py --no-color               # sans couleurs ANSI
python main.py --disk autre.img         # autre fichier-disque pour le système de fichiers
```

## Utilisation du menu

Taper le numéro d'un choix puis Entrée. `0` revient en arrière ou quitte.

| Choix | Fonctions |
|---|---|
| 1. Ordonnanceur | jeu d'exemple, saisie clavier, fichier CSV, processus aléatoires, quantum, un algorithme, Gantt FCFS / SJF / RR, comparaison de tous les algorithmes, export PNG |
| 2. Gestionnaire mémoire | changer la chaîne de références, remplacement pas à pas, comparaison FIFO / LRU / Optimal, anomalie de Belady, traduction d'adresses (MMU + TLB), simulation complète + EAT, calculateur EAT, configuration de la MMU |
| 3. Système de fichiers | ls, créer, importer un vrai fichier, cat, écrire / ajouter, rm, mv, table des inodes, stat, carte des blocs, infos + fsck, formater |
| 4. Démonstration | déroulé complet de la soutenance |
| 5. À propos | version et description |

Au premier passage dans le choix 3, le disque `disk.img` est créé automatiquement.
Il est vide : créer d'abord un fichier (choix 2) avant de lister (choix 1) ou d'afficher la table des inodes (choix 8).

## Résultats attendus

**Ordonnanceur** (jeu d'exemple, quantum = 2) :

| Processus | Arrivée | Durée CPU | Priorité |
|---|---|---|---|
| P1 | 0 | 7 | 3 |
| P2 | 2 | 4 | 1 |
| P3 | 4 | 1 | 4 |
| P4 | 5 | 4 | 2 |
| P5 | 6 | 3 | 5 |

Attente moyenne : FCFS 5,80 · SJF 4,80 · SRTF 3,80 · RR 6,80 · Priorité 6,40 · Priorité préemptive 6,00.

**Mémoire** : chaîne `7 0 1 2 0 3 0 4 2 3 0 3 2 1 2 0 1 7 0 1` avec 3 cadres :
FIFO 15 défauts, LRU 12, Optimal 9. Anomalie de Belady sur `1 2 3 4 1 2 5 1 2 3 4 5` : FIFO passe de 9 à 10 défauts entre 3 et 4 cadres.
Adresse 7831 avec des pages de 1024 octets : page 7, déplacement 663.
EAT avec ε = 20 ns, m = 100 ns, α = 90 % : 130 ns.

**Fichiers** : la démonstration crée `bonjour.txt`, `rapport.md` et `image.bin` (12 blocs, utilise le bloc d'indirection), puis supprime `bonjour.txt` et crée `suite.txt` dont les blocs (6, 24, 25) ne sont pas contigus.

## Structure du dépôt

```
README.md
report.pdf               rapport technique
demo.mp4                 vidéo de démonstration
code/
├── main.py              point d'entrée
├── esinos/
│   ├── __init__.py
│   ├── scheduler.py     ordonnanceur et Gantt
│   ├── memory.py        pagination, MMU, TLB, remplacement, EAT
│   ├── filesystem.py    système de fichiers à inodes (bonus)
│   ├── menu.py          menu interactif et démonstration
│   └── ui.py            affichage (couleurs ANSI, tableaux)
└── exemples/
    └── processus.csv    exemple de fichier de processus (pid,arrivee,duree,priorite)
```

## Limites

- Un seul processeur, pas d'entrées-sorties bloquantes.
- Une MMU par processus, sans identifiant d'espace d'adressage dans la TLB.
- Système de fichiers : un seul répertoire (la racine), pas de droits d'accès ni de journalisation.
