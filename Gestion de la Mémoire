def replacement(refs, capacity, algorithm):
    frames = []
    insert_time = {}
    last_used = {}
    faults = 0
    trace = []
    for i, page in enumerate(refs):
        hit = page in frames
        victim = None
        if not hit:
            faults += 1
            if len(frames) < capacity:
                frames.append(page)
            else:
                if algorithm == 'FIFO':
                    victim = min(frames, key=lambda x: insert_time[x])
                elif algorithm == 'LRU':
                    victim = min(frames, key=lambda x: last_used[x])
                else:  # Optimal: furthest next use, or never used again.
                    def next_use(x):
                        try:
                            return refs.index(x, i + 1)
                        except ValueError:
                            return math.inf
                    victim = max(frames, key=next_use)
                frames[frames.index(victim)] = page
            insert_time[page] = i
        last_used[page] = i
        trace.append((page, list(frames), hit, victim))
    return faults, trace


def memory_replacement_menu():
    refs = sequence('Suite de pages (ex. 7 0 1 2 0 3 0 4) : ')
    capacity = number('Nombre de cadres de page (> 0) : ', 1)
    for alg in ('FIFO', 'LRU', 'Optimal'):
        faults, trace = replacement(refs, capacity, alg)
        print(f'\n=== {alg} ===')
        for page, frames, hit, victim in trace:
            event = 'HIT' if hit else 'DEFAUT'
            suffix = f' | victime : {victim}' if victim is not None else ''
            print(f'Page {page:<4} RAM = {str(frames):<25} {event}{suffix}')
        print(f'Defauts de page : {faults} / {len(refs)}')


def address_menu():
    page_size = number('Taille de page en octets (> 0) : ', 1)
    logical = number('Adresse logique (>= 0) : ')
    page = logical // page_size
    offset = logical % page_size
    print(f'Page = {page}, deplacement (offset) = {offset}')
    frame = input(f'Cadre physique de la page {page} (laisser vide si absente) : ').strip()
    if not frame:
        print('DEFAUT DE PAGE : la page ne se trouve pas en RAM.')
    else:
        try:
            frame_number = int(frame)
            if frame_number < 0:
                raise ValueError
            print(f'Adresse physique = {frame_number} * {page_size} + {offset} = {frame_number * page_size + offset}')
        except ValueError:
            print('Numero de cadre invalide.')


def tlb_menu():
    print('Modele simplifie : acces TLB puis table des pages si echec, sans defaut de page.')
    tlb_time = number('Temps d acces TLB en ns (> 0) : ', 1)
    mem_time = number('Temps d acces memoire en ns (> 0) : ', 1)
    hit_pct = number('Taux de succes du TLB en % (0 a 100) : ')
    if hit_pct > 100:
        print('Le pourcentage doit etre <= 100.'); return
    h = hit_pct / 100
    eat = h * (tlb_time + mem_time) + (1-h) * (tlb_time + 2*mem_time)
    print(f'EAT = {h:.2f} * ({tlb_time} + {mem_time}) + {1-h:.2f} * ({tlb_time} + 2*{mem_time})')
    print(f'EAT = {eat:.2f} ns')


def memory_menu():
    while True:
        print('\n--- Gestionnaire memoire ---')
        print('1. Comparer FIFO / LRU / Optimal')
        print('2. Traduction adresse logique -> physique')
        print('3. Calcul EAT avec TLB')
        print('0. Retour')
        choice = input('Choix : ').strip()
        if choice == '1': memory_replacement_menu()
        elif choice == '2': address_menu()
        elif choice == '3': tlb_menu()
        elif choice == '0': return
        else: print('Choix invalide.')
