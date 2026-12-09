"""
esinos — Noyau de système d'exploitation simulé (espace utilisateur).

Projet 4 — Systèmes d'Exploitation (ESIN / UIR).

Modules :
    scheduler   : ordonnanceur de processus (FCFS, SJF, SRTF, RR, Priority)
    memory      : gestionnaire mémoire (pagination, TLB, FIFO/LRU/Optimal, EAT)
    menu        : menu interactif intégré qui relie les deux sous-systèmes
    ui          : petites fonctions d'affichage (couleurs ANSI, tableaux)
"""

__version__ = "1.0.0"
__all__ = ["scheduler", "memory", "menu", "ui"]
