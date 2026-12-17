"""Banco (SQLite puro) e importação de pacotes vindos do celular.

Pacote = um manifesto `arvores-AAAAMMDD-HHMMSS.txt` (JSON, formato em docs/FORMATO-PACOTE.md)
mais as fotos `<uid>.jpg`, numa pasta (ex.: Google Drive) ou dentro de um .zip.
"""
import hashlib
import io
import json
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

from nucleo import STATUS, carregar_especies, mais_recente, validar_manifesto

ESQUEMA = """
CREATE TABLE IF NOT EXISTS especies (
    id TEXT PRIMARY KEY, nome TEXT NOT NULL, cientifico TEXT NOT NULL, tipo TEXT,
    genero INTEGER DEFAULT 0, origem TEXT, sinais TEXT, situacao TEXT,
    ameacada INTEGER DEFAULT 0, sinonimos TEXT, cadastro TEXT DEFAULT 'guia'
);
CREATE TABLE IF NOT EXISTS arvores (
    id INTEGER PRIMARY KEY, uid TEXT UNIQUE NOT NULL, codigo TEXT,
    especie_id TEXT REFERENCES especies(id), status TEXT NOT NULL DEFAULT 'a_identificar',
    lat REAL, lon REAL, precisao REAL, observacoes TEXT, etiquetas TEXT,
    criada_em TEXT, atualizada_em TEXT, importada_em TEXT
);
CREATE TABLE IF NOT EXISTS fotos (
    id INTEGER PRIMARY KEY, uid TEXT UNIQUE NOT NULL,
    arvore_id INTEGER NOT NULL REFERENCES arvores(id),
    arquivo TEXT NOT NULL, sha256 TEXT UNIQUE NOT NULL, parte TEXT, tirada_em TEXT,
    lat REAL, lon REAL, precisao REAL, direcao REAL, origem TEXT DEFAULT 'app'
);
CREATE INDEX IF NOT EXISTS ix_fotos_arvore ON fotos(arvore_id);
CREATE TABLE IF NOT EXISTS identificacoes (
    id INTEGER PRIMARY KEY, arvore_id INTEGER NOT NULL REFERENCES arvores(id),
    motor TEXT NOT NULL, em TEXT NOT NULL, candidatos TEXT NOT NULL, origem TEXT
);
CREATE TABLE IF NOT EXISTS importacoes (
    id INTEGER PRIMARY KEY, nome TEXT NOT NULL, sha256 TEXT UNIQUE NOT NULL,
    em TEXT NOT NULL, resumo TEXT
);
"""


def agora():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def conectar(caminho):
    conn = sqlite3.connect(caminho)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    return conn


def iniciar(conn, especies=None):
    conn.executescript(ESQUEMA)
    sincronizar_especies(conn, especies if especies is not None else carregar_especies())
    conn.commit()


def sincronizar_especies(conn, especies):
    """Upsert das espécies do guia; espécies cadastradas pelo usuário ficam intocadas."""
    for e in especies:
        conn.execute(
            """INSERT INTO especies (id, nome, cientifico, tipo, genero, origem, sinais, situacao, ameacada, sinonimos, cadastro)
               VALUES (?,?,?,?,?,?,?,?,?,?, 'guia')
               ON CONFLICT(id) DO UPDATE SET nome=excluded.nome, cientifico=excluded.cientifico, tipo=excluded.tipo,
                 genero=excluded.genero, origem=excluded.origem, sinais=excluded.sinais, situacao=excluded.situacao,
                 ameacada=excluded.ameacada, sinonimos=excluded.sinonimos
               WHERE especies.cadastro = 'guia'""",
            (e['id'], e['nome'], e['cientifico'], e.get('tipo'), int(bool(e.get('genero'))), e.get('origem'),
             json.dumps(e.get('sinais', []), ensure_ascii=False), e.get('situacao'), int(bool(e.get('ameacada'))),
             json.dumps(e.get('sinonimos', []), ensure_ascii=False)))


# ---------------------------------------------------------------------------------------------
# Importação
# ---------------------------------------------------------------------------------------------

def _sha(dados):
    return hashlib.sha256(dados).hexdigest()


def _salvar_foto(dir_fotos, dados, tirada_em, uid):
    sub = (tirada_em or agora())[:7].replace('-', '/')  # AAAA/MM
    destino = Path(dir_fotos) / sub
    destino.mkdir(parents=True, exist_ok=True)
    nome = f'{uid}.jpg'
    (destino / nome).write_bytes(dados)
    return f'{sub}/{nome}'


def importar_manifesto(conn, manifesto, ler_foto, dir_fotos, nome_pacote, conteudo_manifesto=None):
    """Importa um manifesto já lido. `ler_foto(nome_arquivo) -> bytes | None`.

    Idempotente: pacote repetido (mesmo conteúdo) é pulado; árvore pelo `uid` (a versão mais recente vence);
    foto pelo `uid` e pelo SHA-256 do arquivo. Devolve dict-resumo.
    """
    resumo = {'pacote': nome_pacote, 'arvores_novas': 0, 'arvores_atualizadas': 0, 'fotos_novas': 0,
              'fotos_repetidas': 0, 'fotos_faltando': [], 'erros': [], 'pulado': False}
    erros = validar_manifesto(manifesto)
    if erros:
        resumo['erros'] = erros
        return resumo
    sha_pacote = _sha(conteudo_manifesto if conteudo_manifesto is not None
                      else json.dumps(manifesto, sort_keys=True).encode())
    if conn.execute('SELECT 1 FROM importacoes WHERE sha256=?', (sha_pacote,)).fetchone():
        resumo['pulado'] = True
        return resumo

    especies_validas = {r['id'] for r in conn.execute('SELECT id FROM especies')}
    ids = {}
    for a in manifesto.get('arvores') or []:
        eid = a.get('especie_id') if a.get('especie_id') in especies_validas else None
        status = a.get('status') if a.get('status') in STATUS else 'a_identificar'
        if eid is None and status != 'a_identificar':
            status = 'a_identificar' if not a.get('identificacoes') else 'sugerida'
        existente = conn.execute('SELECT id, atualizada_em FROM arvores WHERE uid=?', (a['uid'],)).fetchone()
        campos = (eid, status, a.get('lat'), a.get('lon'), a.get('precisao'), a.get('observacoes'),
                  a.get('etiquetas'), a.get('atualizada_em') or a.get('criada_em'))
        if existente is None:
            cur = conn.execute(
                """INSERT INTO arvores (uid, especie_id, status, lat, lon, precisao, observacoes, etiquetas,
                                         atualizada_em, criada_em, importada_em)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (a['uid'], *campos, a.get('criada_em'), agora()))
            ids[a['uid']] = cur.lastrowid
            resumo['arvores_novas'] += 1
        else:
            ids[a['uid']] = existente['id']
            if mais_recente(a.get('atualizada_em'), existente['atualizada_em']):
                conn.execute(
                    """UPDATE arvores SET especie_id=?, status=?, lat=?, lon=?, precisao=?, observacoes=?,
                                         etiquetas=?, atualizada_em=? WHERE id=?""",
                    (*campos, existente['id']))
                resumo['arvores_atualizadas'] += 1
        for ident in a.get('identificacoes') or []:
            em = ident.get('em') or agora()
            ja = conn.execute('SELECT 1 FROM identificacoes WHERE arvore_id=? AND motor=? AND em=?',
                              (ids[a['uid']], ident.get('motor') or '?', em)).fetchone()
            if not ja:
                conn.execute('INSERT INTO identificacoes (arvore_id, motor, em, candidatos, origem) VALUES (?,?,?,?,?)',
                             (ids[a['uid']], ident.get('motor') or '?', em,
                              json.dumps(ident.get('candidatos') or [], ensure_ascii=False), 'celular'))

    for f in manifesto.get('fotos') or []:
        if conn.execute('SELECT 1 FROM fotos WHERE uid=?', (f['uid'],)).fetchone():
            resumo['fotos_repetidas'] += 1
            continue
        nome = Path(f['arquivo']).name
        dados = ler_foto(nome)
        if dados is None:
            resumo['fotos_faltando'].append(nome)
            continue
        sha = _sha(dados)
        if conn.execute('SELECT 1 FROM fotos WHERE sha256=?', (sha,)).fetchone():
            resumo['fotos_repetidas'] += 1
            continue
        arquivo = _salvar_foto(dir_fotos, dados, f.get('tirada_em'), f['uid'])
        conn.execute(
            """INSERT INTO fotos (uid, arvore_id, arquivo, sha256, parte, tirada_em, lat, lon, precisao, direcao, origem)
               VALUES (?,?,?,?,?,?,?,?,?,?, 'app')""",
            (f['uid'], ids[f['arvore_uid']], arquivo, sha, f.get('parte'), f.get('tirada_em'),
             f.get('lat'), f.get('lon'), f.get('precisao'), f.get('direcao')))
        resumo['fotos_novas'] += 1

    # Pacote com foto faltando não é registrado: ao chegar o resto (sincronização do Drive atrasada),
    # importar de novo completa o que faltou — o resto é idempotente.
    if not resumo['fotos_faltando']:
        conn.execute('INSERT INTO importacoes (nome, sha256, em, resumo) VALUES (?,?,?,?)',
                     (nome_pacote, sha_pacote, agora(), json.dumps(resumo, ensure_ascii=False)))
    conn.commit()
    return resumo


def _eh_manifesto(nome):
    n = nome.lower()
    return n.startswith('arvores-') and (n.endswith('.txt') or n.endswith('.json'))


def importar_pasta(conn, pasta, dir_fotos):
    """Importa todos os manifestos `arvores-*.txt|json` e pacotes `.zip` de uma pasta (ex.: Google Drive)."""
    pasta = Path(pasta)
    resumos = []
    for caminho in sorted(pasta.iterdir()):
        if caminho.is_file() and _eh_manifesto(caminho.name):
            bruto = caminho.read_bytes()
            try:
                manifesto = json.loads(bruto.decode('utf-8-sig'))
            except ValueError as e:
                resumos.append({'pacote': caminho.name, 'erros': [f'JSON inválido: {e}']})
                continue

            def ler(nome, _p=pasta):
                alvo = _p / nome
                return alvo.read_bytes() if alvo.is_file() else None
            resumos.append(importar_manifesto(conn, manifesto, ler, dir_fotos, caminho.name, bruto))
        elif caminho.is_file() and caminho.suffix.lower() == '.zip':
            resumos.extend(importar_zip(conn, caminho.read_bytes(), dir_fotos, caminho.name))
    return resumos


def importar_zip(conn, dados_zip, dir_fotos, nome_zip):
    resumos = []
    try:
        z = zipfile.ZipFile(io.BytesIO(dados_zip))
    except zipfile.BadZipFile:
        return [{'pacote': nome_zip, 'erros': ['arquivo .zip inválido']}]
    with z:
        nomes = {Path(n).name: n for n in z.namelist() if not n.endswith('/')}
        for curto, completo in nomes.items():
            if not _eh_manifesto(curto):
                continue
            bruto = z.read(completo)
            try:
                manifesto = json.loads(bruto.decode('utf-8-sig'))
            except ValueError as e:
                resumos.append({'pacote': f'{nome_zip}:{curto}', 'erros': [f'JSON inválido: {e}']})
                continue

            def ler(nome):
                return z.read(nomes[nome]) if nome in nomes else None
            resumos.append(importar_manifesto(conn, manifesto, ler, dir_fotos, f'{nome_zip}:{curto}', bruto))
    if not resumos:
        resumos.append({'pacote': nome_zip, 'erros': ['nenhum manifesto arvores-*.txt dentro do .zip']})
    return resumos


def importar_arquivos(conn, arquivos, dir_fotos):
    """Upload pela tela: `arquivos` = [(nome, bytes)] — zips, manifestos e fotos misturados."""
    resumos, fotos = [], {}
    for nome, dados in arquivos:
        if nome.lower().endswith('.zip'):
            resumos.extend(importar_zip(conn, dados, dir_fotos, nome))
        elif not _eh_manifesto(nome):
            fotos[Path(nome).name] = dados
    for nome, dados in arquivos:
        if _eh_manifesto(nome):
            try:
                manifesto = json.loads(dados.decode('utf-8-sig'))
            except ValueError as e:
                resumos.append({'pacote': nome, 'erros': [f'JSON inválido: {e}']})
                continue
            resumos.append(importar_manifesto(conn, manifesto, fotos.get, dir_fotos, nome, dados))
    return resumos
