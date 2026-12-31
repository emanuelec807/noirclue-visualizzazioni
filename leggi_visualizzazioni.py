"""Legge le visualizzazioni pubbliche degli 8 canali e aggiorna visualizzazioni.json.

Usa solo dati pubblici, con la chiave API di YouTube nella variabile YOUTUBE_API_KEY
(nel repository: Settings > Secrets and variables > Actions). Nessuna dipendenza da installare.
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'visualizzazioni.json')
CANALI = [
    ('IT', 'Italiano', 'UCN-nZm9lyrZAmhWBKnDSWWw'),
    ('EN', 'Inglese', 'UCWP9V7Bazl0ux2aYOTaB1kw'),
    ('US', 'Romance', 'UCN2liHf3nUAVBJyJn8YKG7g'),
    ('ES', 'Spagnolo', 'UCN9tVJojYGd3XxMB8IVQytQ'),
    ('DE', 'Tedesco', 'UCBM-AQIOrQiS8TxE9UcEhbQ'),
    ('FR', 'Francese', 'UCJR62DWL5YferG7zaH7DUsg'),
    ('BR', 'Brasiliano', 'UCb_2E2ZtYN_IcZzspmx_osA'),
    ('HI', 'Hindi', 'UCKE5X_kgtaOnryupyan_HHQ'),
]
SHORT_MAX = 180  # secondi


def chiama(risorsa, **par):
    par['key'] = os.environ['YOUTUBE_API_KEY']
    url = f'https://www.googleapis.com/youtube/v3/{risorsa}?' + urllib.parse.urlencode(par)
    for giro in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404 and risorsa == 'playlistItems':
                return {'items': []}  # canale ancora senza video pubblici
            if e.code < 500 or giro == 2:
                # mai stampare l'indirizzo: contiene la chiave
                sys.exit(f'YouTube ha risposto {e.code} a {risorsa}')
        except OSError:
            if giro == 2:
                sys.exit(f'YouTube non raggiungibile ({risorsa})')
        time.sleep(5 * (giro + 1))


def secondi(durata):
    m = re.fullmatch(r'P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?', durata or '')
    if not m:
        return 0
    g, h, mi, s = (int(x or 0) for x in m.groups())
    return g * 86400 + h * 3600 + mi * 60 + s


def leggi(chiama=chiama):
    iscritti = {}
    risposta = chiama('channels', part='statistics', id=','.join(c[2] for c in CANALI), maxResults=50)
    for c in risposta.get('items', []):
        iscritti[c['id']] = int(c['statistics'].get('subscriberCount', 0))
    if not iscritti:
        sys.exit('Nessun canale trovato: non cambio il file')

    canali, video = [], []
    for sigla, nome, cid in CANALI:
        ids, pagina = [], None
        while True:
            par = {'part': 'contentDetails', 'playlistId': 'UU' + cid[2:], 'maxResults': 50}
            if pagina:
                par['pageToken'] = pagina
            r = chiama('playlistItems', **par)
            ids += [i['contentDetails']['videoId'] for i in r.get('items', [])]
            pagina = r.get('nextPageToken')
            if not pagina:
                break
        somma = {'shorts': 0, 'lunghi': 0}
        extra = {k: 0 for k in ('mi_piace_shorts', 'mi_piace_lunghi', 'commenti_shorts', 'commenti_lunghi')}
        for n in range(0, len(ids), 50):
            r = chiama('videos', part='snippet,statistics,contentDetails,status', id=','.join(ids[n:n + 50]), maxResults=50)
            for v in r.get('items', []):
                if v['status']['privacyStatus'] != 'public':
                    continue
                viste = int(v['statistics'].get('viewCount', 0))
                tipo = 'shorts' if secondi(v['contentDetails'].get('duration')) <= SHORT_MAX else 'lunghi'
                somma[tipo] += viste
                mi_piace = int(v['statistics'].get('likeCount', 0))
                commenti = int(v['statistics'].get('commentCount', 0))
                extra[f'mi_piace_{tipo}'] += mi_piace
                extra[f'commenti_{tipo}'] += commenti
                video.append({'id': v['id'], 'canale': sigla, 'tipo': tipo, 'viste': viste, 'mi_piace': mi_piace, 'commenti': commenti,
                              'titolo': v['snippet']['title'][:100], 'uscito': v['snippet']['publishedAt']})
        canali.append({'sigla': sigla, 'nome': nome, **somma, 'iscritti': iscritti.get(cid, 0), **extra})
    video.sort(key=lambda v: (-v['viste'], v['id']))
    return canali, video


def aggiorna(canali, video, vecchio, adesso=None):
    adesso = adesso or time.time()
    oggi = datetime.datetime.fromtimestamp(adesso, ZoneInfo('Europe/Rome')).strftime('%Y-%m-%d')
    tot = {k: sum(c[k] for c in canali) for k in ('shorts', 'lunghi', 'iscritti')}
    # un totale per giorno: l'ultimo letto quel giorno
    giorni = [g for g in vecchio.get('giorni', []) if g['giorno'] != oggi]
    giorni.append({'giorno': oggi, **tot, 'canali': {c['sigla']: [c['shorts'], c['lunghi']] for c in canali}})
    return {'aggiornato': int(adesso * 1000), 'totale': tot, 'canali': canali,
            'giorni': giorni[-90:], 'video': video[:40],
            'lunghi_tutti': [v for v in video if v['tipo'] == 'lunghi']}


if __name__ == '__main__':
    if not os.environ.get('YOUTUBE_API_KEY'):
        print('::warning::Manca la chiave: aggiungi YOUTUBE_API_KEY nei Secrets del repository')
        sys.exit(0)
    try:
        with open(FILE, encoding='utf-8') as f:
            vecchio = json.load(f)
    except FileNotFoundError:
        vecchio = {}
    nuovo = aggiorna(*leggi(), vecchio)
    # niente salvataggio se i numeri sono gli stessi e l'ultimo ha meno di 30 minuti
    uguali = all(nuovo[k] == vecchio.get(k) for k in ('totale', 'canali', 'giorni'))
    if uguali and nuovo['aggiornato'] - vecchio['aggiornato'] < 30 * 60 * 1000:
        print('Numeri invariati', nuovo['totale'])
        sys.exit(0)
    with open(FILE, 'w', encoding='utf-8') as f:
        json.dump(nuovo, f, ensure_ascii=False, indent=1)
    print(nuovo['totale'])
