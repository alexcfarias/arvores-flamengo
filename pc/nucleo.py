"""Funções puras do app Árvores do Flamengo (sem Flask, sem banco) — testadas em tests/.

A mesma regra de casamento de nomes existe em pwa/guia.js; mudou aqui, mude lá também.
"""
import json
import math
import unicodedata
from pathlib import Path

FORMATO_PACOTE = 'arvores-flamengo/1'
STATUS = ('a_identificar', 'sugerida', 'confirmada')
PARTES = ('inteira', 'folha', 'tronco', 'flor', 'fruto', 'outra')
NIVEL_ORDEM = {'especie': 0, 'genero': 1, 'fora': 2}

RAIZ = Path(__file__).resolve().parent.parent
ARQ_ESPECIES = RAIZ / 'pwa' / 'especies.json'


def carregar_especies(caminho=ARQ_ESPECIES):
    with open(caminho, encoding='utf-8') as f:
        return json.load(f)['especies']


def normalizar_nome(nome):
    """'Erythrina × fluminensis' → 'erythrina fluminensis'; sem acentos, minúsculas."""
    if not nome:
        return ''
    s = unicodedata.normalize('NFKD', str(nome))
    s = ''.join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace('×', ' ')
    palavras = [p for p in s.replace('.', ' ').split() if p not in ('x', 'subsp', 'var', 'f', 'spp', 'sp')]
    return ' '.join(palavras)


def _binomio(nome):
    return ' '.join(normalizar_nome(nome).split()[:2])


def montar_indice(especies):
    """Índices binômio→id e gênero→(id do grupo ou None, [ids das espécies do gênero])."""
    por_binomio, por_genero = {}, {}
    for e in especies:
        if e.get('genero'):
            g = normalizar_nome(e['cientifico']).split()[0]
            grupo = por_genero.setdefault(g, {'grupo': None, 'ids': []})
            grupo['grupo'] = e['id']
            continue
        for nome in [e['cientifico'], *e.get('sinonimos', [])]:
            b = _binomio(nome)
            if len(b.split()) == 2:
                por_binomio.setdefault(b, e['id'])
            g = b.split()[0] if b else ''
            if g:
                grupo = por_genero.setdefault(g, {'grupo': None, 'ids': []})
                if e['id'] not in grupo['ids']:
                    grupo['ids'].append(e['id'])
    return {'binomio': por_binomio, 'genero': por_genero}


def casar_nome(cientifico, indice):
    """Devolve (nivel, especie_id, parecidas): nivel ∈ especie|genero|fora."""
    b = _binomio(cientifico)
    if not b:
        return 'fora', None, []
    if b in indice['binomio']:
        return 'especie', indice['binomio'][b], []
    g = indice['genero'].get(b.split()[0])
    if g:
        return 'genero', g['grupo'], list(g['ids'])
    return 'fora', None, []


def ordenar_candidatos(candidatos, indice):
    """candidatos: [{'cientifico', 'score', ...}] do Pl@ntNet → mesmos dicts com nivel/especie_id/parecidas,
    espécies do guia primeiro, depois gênero do guia, depois fora; score decrescente dentro de cada nível."""
    saida = []
    for c in candidatos:
        nivel, eid, parecidas = casar_nome(c.get('cientifico'), indice)
        saida.append({**c, 'nivel': nivel, 'especie_id': eid, 'parecidas': parecidas})
    saida.sort(key=lambda c: (NIVEL_ORDEM[c['nivel']], -(c.get('score') or 0)))
    return saida


def candidatos_plantnet(resposta):
    """Resposta JSON do Pl@ntNet /v2/identify → [{'cientifico','score','nomes_populares','familia'}]."""
    saida = []
    for r in (resposta or {}).get('results', []):
        sp = r.get('species') or {}
        saida.append({
            'cientifico': sp.get('scientificNameWithoutAuthor') or sp.get('scientificName') or '',
            'score': float(r.get('score') or 0),
            'nomes_populares': sp.get('commonNames') or [],
            'familia': ((sp.get('family') or {}).get('scientificNameWithoutAuthor')) or '',
        })
    return saida


def distancia_m(lat1, lon1, lat2, lon2):
    """Haversine em metros."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def validar_manifesto(m):
    """Erros do manifesto (lista vazia = ok). Não confere arquivos de foto — isso é do importador."""
    erros = []
    if not isinstance(m, dict):
        return ['manifesto não é um objeto JSON']
    if m.get('formato') != FORMATO_PACOTE:
        erros.append(f"formato desconhecido: {m.get('formato')!r}")
    uids = set()
    for i, a in enumerate(m.get('arvores') or []):
        if not a.get('uid'):
            erros.append(f'árvore {i} sem uid')
        uids.add(a.get('uid'))
        if a.get('status') and a['status'] not in STATUS:
            erros.append(f"árvore {a.get('uid')}: status inválido {a['status']!r}")
    for i, f in enumerate(m.get('fotos') or []):
        if not f.get('uid') or not f.get('arquivo'):
            erros.append(f'foto {i} sem uid ou arquivo')
        elif f.get('arvore_uid') not in uids:
            erros.append(f"foto {f['uid']}: árvore {f.get('arvore_uid')!r} não está no manifesto")
        if '/' in (f.get('arquivo') or '').replace('fotos/', '', 1) or '..' in (f.get('arquivo') or ''):
            erros.append(f"foto {f.get('uid')}: nome de arquivo inválido")
    return erros


def mais_recente(a, b):
    """Compara dois ISO-8601 (ou None); True se a for mais recente que b."""
    if not a:
        return False
    if not b:
        return True
    return a > b
