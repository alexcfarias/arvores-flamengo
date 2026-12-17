"""Árvores do Parque do Flamengo — app do computador (acervo, mapa, busca, identificação, importação).

Rodar: run.bat (cria .venv, instala dependências e abre http://127.0.0.1:5050).
"""
import csv
import io
import json
import os
import sys
from pathlib import Path

import requests
from flask import (Flask, Response, abort, flash, redirect, render_template, request, send_file,
                   url_for)
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acervo  # noqa: E402
from nucleo import (PARTES, STATUS, candidatos_plantnet, montar_indice, normalizar_nome,  # noqa: E402
                    ordenar_candidatos)

RAIZ = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get('ARVORES_DATA_DIR', RAIZ / 'data'))
DIR_FOTOS = DATA / 'fotos'
DIR_MINI = DATA / 'miniaturas'
ARQ_DB = DATA / 'arvores.db'
DIR_REF = Path(os.environ.get('REF_FOTOS_DIR', r'D:\Projetos\Arvores Parque do Flamengo\Fotos'))
PLANTNET_URL = 'https://my-api.plantnet.org/v2/identify/{projeto}'
ORGAO_PLANTNET = {'inteira': 'habit', 'folha': 'leaf', 'flor': 'flower', 'fruto': 'fruit',
                  'tronco': 'bark', 'outra': 'auto'}
ROTULO_STATUS = {'a_identificar': 'A identificar', 'sugerida': 'Sugerida', 'confirmada': 'Confirmada'}
ROTULO_PARTE = {'inteira': 'Árvore inteira', 'folha': 'Folha', 'tronco': 'Tronco', 'flor': 'Flor',
                'fruto': 'Fruto', 'outra': 'Outra'}

for d in (DATA, DIR_FOTOS, DIR_MINI):
    d.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
_chave = DATA / '.secret_key'
if not _chave.exists():
    _chave.write_bytes(os.urandom(32))
app.secret_key = os.environ.get('SECRET_KEY') or _chave.read_bytes()
app.config['MAX_CONTENT_LENGTH'] = 1024 * 1024 * 1024  # 1 GB por envio

with acervo.conectar(ARQ_DB) as _c:
    acervo.iniciar(_c)


def db():
    from flask import g
    if 'db' not in g:
        g.db = acervo.conectar(ARQ_DB)
    return g.db


@app.teardown_appcontext
def _fechar(_exc):
    from flask import g
    conn = g.pop('db', None)
    if conn is not None:
        conn.close()


def chave_plantnet():
    k = os.environ.get('PLANTNET_API_KEY')
    arq = DATA / 'plantnet_key.txt'
    if not k and arq.exists():
        k = arq.read_text(encoding='utf-8').strip()
    return k or None


def pasta_importacao():
    if os.environ.get('IMPORT_DIR'):
        return os.environ['IMPORT_DIR']
    arq = DATA / 'import_dir.txt'
    return arq.read_text(encoding='utf-8').strip() if arq.exists() else ''


def especies_dict():
    out = {}
    for r in db().execute('SELECT * FROM especies ORDER BY tipo, nome'):
        e = dict(r)
        e['sinais'] = json.loads(e['sinais'] or '[]')
        e['sinonimos'] = json.loads(e['sinonimos'] or '[]')
        out[e['id']] = e
    return out


def indice_guia():
    return montar_indice([{**e, 'genero': bool(e['genero'])} for e in especies_dict().values()])


@app.context_processor
def _globais():
    return {'ROTULO_STATUS': ROTULO_STATUS, 'ROTULO_PARTE': ROTULO_PARTE}


@app.template_filter('data')
def _data(v):
    if not v:
        return ''
    return f'{v[8:10]}/{v[5:7]}/{v[0:4]} {v[11:16]}'.strip()


# ---------------------------------------------------------------------------------------------
# Mapa e busca
# ---------------------------------------------------------------------------------------------

def _consulta_arvores(args):
    where, params = [], []
    q = (args.get('q') or '').strip()
    if q:
        n = f'%{normalizar_nome(q)}%'
        like = f'%{q.lower()}%'
        where.append("""(lower(coalesce(e.nome,'')) LIKE ? OR lower(coalesce(e.cientifico,'')) LIKE ?
                        OR lower(coalesce(a.observacoes,'')) LIKE ? OR lower(coalesce(a.etiquetas,'')) LIKE ?
                        OR lower(coalesce(a.codigo,'')) LIKE ? OR lower(coalesce(e.nome,'')) LIKE ?)""")
        params += [like, like, like, like, like, n]
    if args.get('especie'):
        where.append('a.especie_id = ?')
        params.append(args['especie'])
    if args.get('status') in STATUS:
        where.append('a.status = ?')
        params.append(args['status'])
    if args.get('parte') in PARTES:
        where.append('EXISTS (SELECT 1 FROM fotos f2 WHERE f2.arvore_id=a.id AND f2.parte=?)')
        params.append(args['parte'])
    if args.get('de'):
        where.append('EXISTS (SELECT 1 FROM fotos f3 WHERE f3.arvore_id=a.id AND substr(f3.tirada_em,1,10) >= ?)')
        params.append(args['de'])
    if args.get('ate'):
        where.append('EXISTS (SELECT 1 FROM fotos f4 WHERE f4.arvore_id=a.id AND substr(f4.tirada_em,1,10) <= ?)')
        params.append(args['ate'])
    sql = f"""SELECT a.*, e.nome AS especie_nome, e.cientifico AS especie_cientifico, e.ameacada,
                     (SELECT count(*) FROM fotos f WHERE f.arvore_id=a.id) AS n_fotos,
                     (SELECT f.id FROM fotos f WHERE f.arvore_id=a.id ORDER BY (f.parte='inteira') DESC, f.tirada_em
                      LIMIT 1) AS foto_capa,
                     (SELECT max(f.tirada_em) FROM fotos f WHERE f.arvore_id=a.id) AS ultima_foto
              FROM arvores a LEFT JOIN especies e ON e.id = a.especie_id
              {'WHERE ' + ' AND '.join(where) if where else ''}
              ORDER BY ultima_foto DESC"""
    return [dict(r) for r in db().execute(sql, params)]


@app.route('/')
def mapa():
    arvores = _consulta_arvores(request.args)
    pontos = [{'id': a['id'], 'lat': a['lat'], 'lon': a['lon'], 'status': a['status'],
               'nome': a['especie_nome'] or 'A identificar', 'n_fotos': a['n_fotos'],
               'capa': url_for('miniatura', foto_id=a['foto_capa']) if a['foto_capa'] else None,
               'url': url_for('arvore', arvore_id=a['id'])}
              for a in arvores if a['lat'] is not None and a['lon'] is not None]
    return render_template('mapa.html', arvores=arvores, pontos=pontos, especies=especies_dict(),
                           filtros=request.args, partes=PARTES)


# ---------------------------------------------------------------------------------------------
# Árvore
# ---------------------------------------------------------------------------------------------

def _arvore_ou_404(arvore_id):
    a = db().execute('SELECT * FROM arvores WHERE id=?', (arvore_id,)).fetchone()
    if a is None:
        abort(404)
    return dict(a)


@app.route('/arvores/<int:arvore_id>')
def arvore(arvore_id):
    a = _arvore_ou_404(arvore_id)
    fotos = [dict(r) for r in db().execute('SELECT * FROM fotos WHERE arvore_id=? ORDER BY tirada_em', (arvore_id,))]
    especies = especies_dict()
    indice = indice_guia()
    idents = []
    for r in db().execute('SELECT * FROM identificacoes WHERE arvore_id=? ORDER BY em DESC', (arvore_id,)):
        cand = json.loads(r['candidatos'] or '[]')
        idents.append({**dict(r), 'candidatos': ordenar_candidatos(cand, indice)})
    vizinhas = []
    if a['lat'] is not None:
        from nucleo import distancia_m
        for r in db().execute('SELECT a.id, a.lat, a.lon, e.nome FROM arvores a LEFT JOIN especies e '
                              'ON e.id=a.especie_id WHERE a.id<>? AND a.lat IS NOT NULL', (arvore_id,)):
            d = distancia_m(a['lat'], a['lon'], r['lat'], r['lon'])
            if d <= 15:
                vizinhas.append({'id': r['id'], 'nome': r['nome'] or 'A identificar', 'dist': d})
        vizinhas.sort(key=lambda v: v['dist'])
    esp = especies.get(a['especie_id'])
    return render_template('arvore.html', a=a, fotos=fotos, especies=especies, esp=esp, idents=idents,
                           vizinhas=vizinhas, refs=fotos_referencia(esp) if esp else [],
                           tem_chave=bool(chave_plantnet()))


@app.route('/arvores/<int:arvore_id>/salvar', methods=['POST'])
def arvore_salvar(arvore_id):
    _arvore_ou_404(arvore_id)
    f = request.form
    especie_id = f.get('especie_id') or None
    if especie_id and not db().execute('SELECT 1 FROM especies WHERE id=?', (especie_id,)).fetchone():
        especie_id = None
    status = f.get('status') if f.get('status') in STATUS else 'a_identificar'
    if not especie_id:
        status = 'a_identificar'

    def num(nome):
        try:
            return float(f.get(nome, '').replace(',', '.'))
        except ValueError:
            return None
    db().execute("""UPDATE arvores SET especie_id=?, status=?, codigo=?, observacoes=?, etiquetas=?,
                    lat=coalesce(?, lat), lon=coalesce(?, lon), atualizada_em=? WHERE id=?""",
                 (especie_id, status, f.get('codigo') or None, f.get('observacoes') or None,
                  f.get('etiquetas') or None, num('lat'), num('lon'), acervo.agora(), arvore_id))
    db().commit()
    flash('Árvore salva.', 'success')
    return redirect(url_for('arvore', arvore_id=arvore_id))


@app.route('/arvores/<int:arvore_id>/confirmar', methods=['POST'])
def arvore_confirmar(arvore_id):
    _arvore_ou_404(arvore_id)
    eid = request.form.get('especie_id')
    if not db().execute('SELECT 1 FROM especies WHERE id=?', (eid,)).fetchone():
        flash('Espécie não está no cadastro.', 'danger')
    else:
        db().execute("UPDATE arvores SET especie_id=?, status='confirmada', atualizada_em=? WHERE id=?",
                     (eid, acervo.agora(), arvore_id))
        db().commit()
        flash('Identificação confirmada.', 'success')
    return redirect(url_for('arvore', arvore_id=arvore_id))


def _escolher_fotos_identificacao(fotos, maximo=5):
    """Até 5 fotos, uma de cada parte primeiro (o Pl@ntNet acerta mais com órgãos diferentes)."""
    escolhidas, vistas = [], set()
    for f in fotos:
        if f['parte'] not in vistas:
            escolhidas.append(f)
            vistas.add(f['parte'])
    for f in fotos:
        if f not in escolhidas:
            escolhidas.append(f)
    return escolhidas[:maximo]


def _jpeg_reduzido(caminho, lado=1280):
    with Image.open(caminho) as im:
        im = ImageOps.exif_transpose(im).convert('RGB')
        im.thumbnail((lado, lado))
        buf = io.BytesIO()
        im.save(buf, 'JPEG', quality=85)
        return buf.getvalue()


@app.route('/arvores/<int:arvore_id>/identificar', methods=['POST'])
def arvore_identificar(arvore_id):
    _arvore_ou_404(arvore_id)
    chave = chave_plantnet()
    if not chave:
        flash('Configure a chave do Pl@ntNet em data/plantnet_key.txt (ver README).', 'warning')
        return redirect(url_for('arvore', arvore_id=arvore_id))
    fotos = [dict(r) for r in db().execute('SELECT * FROM fotos WHERE arvore_id=? ORDER BY tirada_em', (arvore_id,))]
    if not fotos:
        flash('Esta árvore não tem fotos.', 'warning')
        return redirect(url_for('arvore', arvore_id=arvore_id))
    escolhidas = _escolher_fotos_identificacao(fotos)
    arquivos = [('images', (f"{f['uid']}.jpg", _jpeg_reduzido(DIR_FOTOS / f['arquivo']), 'image/jpeg'))
                for f in escolhidas]
    dados = [('organs', ORGAO_PLANTNET.get(f['parte'], 'auto')) for f in escolhidas]
    try:
        r = requests.post(PLANTNET_URL.format(projeto='all'),
                          params={'api-key': chave, 'lang': 'pt', 'nb-results': 10, 'include-related-images': 'false'},
                          files=arquivos, data=dados, timeout=60)
    except requests.RequestException as e:
        flash(f'Pl@ntNet não respondeu: {e}', 'danger')
        return redirect(url_for('arvore', arvore_id=arvore_id))
    if r.status_code == 404:
        candidatos = []
    elif r.status_code != 200:
        flash(f'Pl@ntNet recusou ({r.status_code}): {r.text[:200]}', 'danger')
        return redirect(url_for('arvore', arvore_id=arvore_id))
    else:
        candidatos = candidatos_plantnet(r.json())
    db().execute('INSERT INTO identificacoes (arvore_id, motor, em, candidatos, origem) VALUES (?,?,?,?,?)',
                 (arvore_id, 'plantnet', acervo.agora(), json.dumps(candidatos, ensure_ascii=False), 'pc'))
    a = _arvore_ou_404(arvore_id)
    if a['status'] == 'a_identificar':
        melhor = ordenar_candidatos(candidatos, indice_guia())
        if melhor and melhor[0]['nivel'] == 'especie':
            db().execute("UPDATE arvores SET especie_id=?, status='sugerida', atualizada_em=? WHERE id=?",
                         (melhor[0]['especie_id'], acervo.agora(), arvore_id))
    db().commit()
    flash('Pl@ntNet não reconheceu a planta.' if not candidatos else
          f'Pl@ntNet devolveu {len(candidatos)} candidato(s).', 'info' if candidatos else 'warning')
    return redirect(url_for('arvore', arvore_id=arvore_id))


# ---------------------------------------------------------------------------------------------
# Espécies
# ---------------------------------------------------------------------------------------------

def fotos_referencia(esp):
    """Fotos do guia (pasta DIR_REF) cujo nome contém o binômio ou o gênero da espécie."""
    if not esp or not DIR_REF.is_dir():
        return []
    alvo = normalizar_nome(esp['cientifico'])
    saida = []
    for p in sorted(DIR_REF.iterdir()):
        if p.suffix.lower() in ('.jpg', '.jpeg', '.png') and alvo and alvo in normalizar_nome(p.stem.replace('-', ' ')):
            saida.append(p.name)
    return saida[:6]


@app.route('/referencia/<path:nome>')
def referencia(nome):
    alvo = (DIR_REF / nome).resolve()
    if DIR_REF.resolve() not in alvo.parents or not alvo.is_file():
        abort(404)
    return send_file(alvo)


@app.route('/especies')
def especies():
    contagem = {r['especie_id']: r['n'] for r in
                db().execute('SELECT especie_id, count(*) n FROM arvores WHERE especie_id IS NOT NULL GROUP BY especie_id')}
    return render_template('especies.html', especies=especies_dict(), contagem=contagem)


@app.route('/especies/<especie_id>')
def especie(especie_id):
    esp = especies_dict().get(especie_id)
    if not esp:
        abort(404)
    arvores = _consulta_arvores({'especie': especie_id})
    pontos = [{'id': a['id'], 'lat': a['lat'], 'lon': a['lon'], 'status': a['status'], 'nome': esp['nome'],
               'n_fotos': a['n_fotos'], 'capa': url_for('miniatura', foto_id=a['foto_capa']) if a['foto_capa'] else None,
               'url': url_for('arvore', arvore_id=a['id'])} for a in arvores if a['lat'] is not None]
    return render_template('especie.html', esp=esp, arvores=arvores, pontos=pontos, refs=fotos_referencia(esp))


# ---------------------------------------------------------------------------------------------
# Fotos
# ---------------------------------------------------------------------------------------------

def _foto_ou_404(foto_id):
    f = db().execute('SELECT * FROM fotos WHERE id=?', (foto_id,)).fetchone()
    if f is None:
        abort(404)
    return f


@app.route('/fotos/<int:foto_id>')
def foto(foto_id):
    return send_file(DIR_FOTOS / _foto_ou_404(foto_id)['arquivo'])


@app.route('/miniaturas/<int:foto_id>')
def miniatura(foto_id):
    f = _foto_ou_404(foto_id)
    destino = DIR_MINI / f'{f["uid"]}.jpg'
    if not destino.exists():
        destino.write_bytes(_jpeg_reduzido(DIR_FOTOS / f['arquivo'], lado=360))
    return send_file(destino, max_age=86400)


# ---------------------------------------------------------------------------------------------
# Importação e exportação
# ---------------------------------------------------------------------------------------------

@app.route('/importar', methods=['GET', 'POST'])
def importar():
    resumos = None
    if request.method == 'POST':
        if request.form.get('modo') == 'pasta':
            pasta = (request.form.get('pasta') or '').strip().strip('"')
            if not pasta or not Path(pasta).is_dir():
                flash('Pasta não encontrada.', 'danger')
                return redirect(url_for('importar'))
            (DATA / 'import_dir.txt').write_text(pasta, encoding='utf-8')
            resumos = acervo.importar_pasta(db(), pasta, DIR_FOTOS)
        else:
            arquivos = [(a.filename, a.read()) for a in request.files.getlist('arquivos') if a.filename]
            if not arquivos:
                flash('Nenhum arquivo enviado.', 'warning')
                return redirect(url_for('importar'))
            resumos = acervo.importar_arquivos(db(), arquivos, DIR_FOTOS)
        if not resumos:
            flash('Nenhum pacote (arvores-*.txt ou .zip) encontrado.', 'warning')
    historico = [dict(r) for r in db().execute('SELECT * FROM importacoes ORDER BY em DESC LIMIT 30')]
    return render_template('importar.html', resumos=resumos, historico=historico, pasta=pasta_importacao())


def _linhas_export():
    return _consulta_arvores({})


@app.route('/exportar/arvores.csv')
def exportar_csv():
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=';')
    w.writerow(['id', 'uid', 'codigo', 'especie', 'cientifico', 'status', 'lat', 'lon', 'precisao_m',
                'n_fotos', 'ultima_foto', 'etiquetas', 'observacoes'])
    for a in _linhas_export():
        w.writerow([a['id'], a['uid'], a['codigo'] or '', a['especie_nome'] or '', a['especie_cientifico'] or '',
                    a['status'], a['lat'], a['lon'], a['precisao'], a['n_fotos'], a['ultima_foto'] or '',
                    a['etiquetas'] or '', a['observacoes'] or ''])
    return Response('\ufeff' + buf.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': 'attachment; filename=arvores.csv'})


@app.route('/exportar/arvores.geojson')
def exportar_geojson():
    feats = [{'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [a['lon'], a['lat']]},
              'properties': {'id': a['id'], 'especie': a['especie_nome'], 'cientifico': a['especie_cientifico'],
                             'status': a['status'], 'n_fotos': a['n_fotos'], 'codigo': a['codigo']}}
             for a in _linhas_export() if a['lat'] is not None]
    return Response(json.dumps({'type': 'FeatureCollection', 'features': feats}, ensure_ascii=False),
                    mimetype='application/geo+json',
                    headers={'Content-Disposition': 'attachment; filename=arvores.geojson'})


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=int(os.environ.get('PORT', 5050)), debug=False)
