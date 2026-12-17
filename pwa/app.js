/**
 * app.js — coletor do celular: GPS + bússola, fotos por árvore, identificação, envio ao computador.
 */
import * as armazem from './armazem.js';
import { carregarGuia, ordenarCandidatos } from './guia.js';
import { identificar } from './plantnet.js';
import { arquivosParaCompartilhar, montarManifesto, montarZip, selecionarPendentes } from './pacote.js';

const VERSAO = '1.0.0';
const PARTES = [['inteira', 'Árvore inteira'], ['folha', 'Folha'], ['tronco', 'Tronco'], ['flor', 'Flor'],
  ['fruto', 'Fruto'], ['outra', 'Outra']];
const ROTULO_PARTE = Object.fromEntries(PARTES);
const ROTULO_STATUS = { a_identificar: 'A identificar', sugerida: 'Sugerida', confirmada: 'Confirmada' };
const GPS_VALIDO_MS = 60_000;

const estado = {
  guia: null,
  gps: null, // {lat, lon, precisao, em}
  direcao: null,
  atual: null, // uid da árvore em edição
  parte: 'inteira',
  enviando: null, // {arvores, fotos} aguardando confirmação
};

const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...filhos) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? '' : v);
  }
  for (const f of filhos.flat()) if (f !== null && f !== undefined && f !== false) e.append(f);
  return e;
}

function avisar(msg, ms = 4000) {
  const a = $('aviso');
  a.textContent = msg;
  a.hidden = false;
  clearTimeout(avisar.t);
  avisar.t = setTimeout(() => { a.hidden = true; }, ms);
}

const config = {
  get chave() { return localStorage.getItem('plantnet_chave') || ''; },
  get raio() { return Number(localStorage.getItem('raio_mesma') || 8); },
};

const agora = () => new Date().toISOString();

function distancia(lat1, lon1, lat2, lon2) {
  const r = 6371000, rad = Math.PI / 180;
  const dp = (lat2 - lat1) * rad, dl = (lon2 - lon1) * rad;
  const a = Math.sin(dp / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dl / 2) ** 2;
  return 2 * r * Math.asin(Math.sqrt(a));
}

function gpsRecente() {
  return estado.gps && Date.now() - estado.gps.em < GPS_VALIDO_MS ? estado.gps : null;
}

function nomeEspecie(a) {
  const e = a.especie_id && estado.guia.porId.get(a.especie_id);
  return e ? e.nome : 'A identificar';
}

// --- GPS e bússola ---------------------------------------------------------------------------
function iniciarGps() {
  if (!('geolocation' in navigator)) {
    $('gps').textContent = 'GPS indisponível neste navegador';
    return;
  }
  navigator.geolocation.watchPosition((p) => {
    estado.gps = { lat: p.coords.latitude, lon: p.coords.longitude, precisao: p.coords.accuracy, em: Date.now() };
    const m = Math.round(p.coords.accuracy);
    $('gps').textContent = `GPS: ±${m} m`;
    $('gps').classList.toggle('ruim', m > 15);
    // A lista de vizinhas é refeita no máximo a cada 3 s (o GPS atualiza várias vezes por segundo).
    if (!estado.atual && Date.now() - (estado.ultimoPerto || 0) > 3000) {
      estado.ultimoPerto = Date.now();
      renderPerto();
    }
  }, (e) => {
    $('gps').textContent = e.code === 1 ? 'GPS: permissão negada — libere a localização para o app' : 'GPS: sem sinal';
    $('gps').classList.add('ruim');
  }, { enableHighAccuracy: true, maximumAge: 5000, timeout: 30000 });

  const bussola = (ev) => {
    if (ev.webkitCompassHeading != null) estado.direcao = ev.webkitCompassHeading;
    else if (ev.absolute && ev.alpha != null) estado.direcao = (360 - ev.alpha) % 360;
  };
  window.addEventListener('deviceorientationabsolute', bussola);
  window.addEventListener('deviceorientation', bussola);
}

// --- Navegação --------------------------------------------------------------------------------
function irPara(vista) {
  document.querySelectorAll('.vista').forEach((v) => v.classList.toggle('ativa', v.id === vista));
  document.querySelectorAll('.abas button').forEach((b) => b.classList.toggle('ativa', b.dataset.vista === vista));
  if (vista === 'v-arvores') renderListaArvores();
  if (vista === 'v-enviar') renderEnviar();
  if (vista === 'v-coletar') renderColetar();
  window.scrollTo(0, 0);
}

// --- Coletar ----------------------------------------------------------------------------------
async function renderColetar() {
  $('sem-arvore').hidden = !!estado.atual;
  $('com-arvore').hidden = !estado.atual;
  if (estado.atual) await renderArvore();
  else await renderPerto();
}

function itemArvore(a, mini, extra, aoClicar) {
  return el('div', { class: 'item', onclick: aoClicar },
    el('img', { src: mini || 'icon.svg', alt: '' }),
    el('div', { class: 'meio' },
      el('div', { class: 'titulo' }, nomeEspecie(a)),
      el('div', { class: 'sub' }, extra)),
    el('span', { class: `status ${a.status}` }, ROTULO_STATUS[a.status]));
}

async function miniaturaDa(uid) {
  const fotos = await armazem.fotosDaArvore(uid);
  const capa = fotos.find((f) => f.parte === 'inteira') || fotos[0];
  return { mini: capa?.mini, n: fotos.length };
}

async function renderPerto() {
  const alvo = $('perto');
  const g = gpsRecente();
  if (!g) {
    alvo.replaceChildren(el('p', { class: 'sub' }, 'Aguardando o GPS para mostrar as árvores próximas.'));
    return;
  }
  const raio = Math.max(config.raio * 3, 20);
  const perto = [];
  for (const a of await armazem.listarArvores()) {
    if (a.lat == null) continue;
    const d = distancia(g.lat, g.lon, a.lat, a.lon);
    if (d <= raio) perto.push({ a, d });
  }
  perto.sort((x, y) => x.d - y.d);
  if (!perto.length) {
    alvo.replaceChildren(el('p', { class: 'sub' }, `Nenhuma árvore registrada a menos de ${raio} m.`));
    return;
  }
  const itens = [];
  for (const { a, d } of perto) {
    const { mini, n } = await miniaturaDa(a.uid);
    const rotulo = d <= config.raio ? `${Math.round(d)} m — provavelmente a mesma` : `${Math.round(d)} m`;
    itens.push(itemArvore(a, mini, `${rotulo} · ${n} foto(s)`, () => abrirArvore(a.uid)));
  }
  alvo.replaceChildren(...itens);
}

async function novaArvore() {
  const g = gpsRecente();
  if (g && g.precisao > 30 && !confirm(`O GPS está com precisão de ±${Math.round(g.precisao)} m. Criar mesmo assim?`)) return;
  if (!g && !confirm('Sem posição de GPS. Criar a árvore sem coordenada (você pode corrigir no computador)?')) return;
  const a = {
    uid: crypto.randomUUID(), especie_id: null, status: 'a_identificar',
    lat: g?.lat ?? null, lon: g?.lon ?? null, precisao: g?.precisao ?? null,
    observacoes: '', etiquetas: '', criada_em: agora(), atualizada_em: agora(), identificacoes: [], alterada: true,
  };
  await armazem.salvarArvore(a);
  await abrirArvore(a.uid);
}

async function abrirArvore(uid) {
  estado.atual = uid;
  $('resultado').replaceChildren();
  irPara('v-coletar');
}

async function atualizarArvore(mudancas) {
  const a = await armazem.lerArvore(estado.atual);
  Object.assign(a, mudancas, { atualizada_em: agora(), alterada: true });
  await armazem.salvarArvore(a);
  await atualizarBadge();
  return a;
}

async function renderArvore() {
  const a = await armazem.lerArvore(estado.atual);
  if (!a) { estado.atual = null; return renderColetar(); }
  $('arv-nome').textContent = nomeEspecie(a);
  const g = gpsRecente();
  const partesSub = [ROTULO_STATUS[a.status]];
  if (a.lat != null && g) partesSub.push(`a ${Math.round(distancia(g.lat, g.lon, a.lat, a.lon))} m de você`);
  if (a.precisao != null) partesSub.push(`posição ±${Math.round(a.precisao)} m`);
  $('arv-sub').textContent = partesSub.join(' · ');

  $('partes').replaceChildren(...PARTES.map(([k, rot]) => el('button', {
    class: `chip${estado.parte === k ? ' ativo' : ''}`,
    onclick: () => { estado.parte = k; renderArvore(); },
  }, rot)));

  const fotos = await armazem.fotosDaArvore(a.uid);
  $('fotos').replaceChildren(...fotos.map((f) => el('figure', {
    onclick: async () => {
      if (!f.enviada && !confirm('Apagar esta foto?')) return;
      if (f.enviada) return avisar('Foto já enviada ao computador.');
      await armazem.excluirFoto(f.uid);
      renderArvore();
    },
  }, el('img', { src: f.mini, alt: ROTULO_PARTE[f.parte] }), el('figcaption', {}, ROTULO_PARTE[f.parte]))));

  const sel = $('sel-especie');
  sel.replaceChildren(el('option', { value: '' }, '— a identificar —'),
    ...estado.guia.especies.map((e) => el('option', { value: e.id, selected: e.id === a.especie_id }, `${e.nome} (${e.cientifico})`)));
  $('obs').value = a.observacoes || '';
  $('etiquetas').value = a.etiquetas || '';
  $('btn-identificar').disabled = !fotos.some((f) => f.blob);
}

async function miniatura(blob) {
  const bmp = await createImageBitmap(blob, { imageOrientation: 'from-image' });
  const lado = 240;
  const escala = lado / Math.min(bmp.width, bmp.height);
  const c = document.createElement('canvas');
  c.width = lado;
  c.height = lado;
  const w = bmp.width * escala, h = bmp.height * escala;
  c.getContext('2d').drawImage(bmp, (lado - w) / 2, (lado - h) / 2, w, h);
  bmp.close?.();
  return c.toDataURL('image/jpeg', 0.7);
}

async function adicionarFotos(arquivos, daCamera) {
  if (!arquivos.length || !estado.atual) return;
  const g = gpsRecente();
  let a = await armazem.lerArvore(estado.atual);
  for (const arq of arquivos) {
    const foto = {
      uid: crypto.randomUUID(), arvore_uid: a.uid, blob: arq, mini: await miniatura(arq), parte: estado.parte,
      tirada_em: daCamera ? agora() : new Date(arq.lastModified || Date.now()).toISOString(),
      lat: daCamera ? g?.lat ?? null : null, lon: daCamera ? g?.lon ?? null : null,
      precisao: daCamera ? g?.precisao ?? null : null,
      direcao: daCamera && estado.direcao != null ? Math.round(estado.direcao) : null, enviada: false,
    };
    await armazem.salvarFoto(foto);
    // A posição da árvore fica com a leitura mais precisa entre as fotos tiradas junto dela.
    if (foto.precisao != null && (a.precisao == null || foto.precisao < a.precisao)) {
      a = await atualizarArvore({ lat: foto.lat, lon: foto.lon, precisao: foto.precisao });
    }
  }
  if (daCamera && !g) avisar('Foto salva sem GPS — a posição da árvore pode ser ajustada no computador.');
  await atualizarArvore({});
  renderArvore();
}

// --- Identificação ----------------------------------------------------------------------------
async function rodarIdentificacao() {
  if (!config.chave) {
    avisar('Cadastre a chave do Pl@ntNet em Ajustes.');
    return irPara('v-ajustes');
  }
  const alvo = $('resultado');
  alvo.replaceChildren(el('p', { class: 'carregando' }, 'Consultando o Pl@ntNet…'));
  $('btn-identificar').disabled = true;
  try {
    const fotos = await armazem.fotosDaArvore(estado.atual);
    const candidatos = await identificar(fotos, config.chave);
    const a = await armazem.lerArvore(estado.atual);
    const identificacoes = [...(a.identificacoes || []), { motor: 'plantnet', em: agora(), candidatos }];
    const ordenados = ordenarCandidatos(candidatos, estado.guia.indice);
    const mud = { identificacoes };
    if (a.status === 'a_identificar' && ordenados[0]?.nivel === 'especie') {
      mud.especie_id = ordenados[0].especieId;
      mud.status = 'sugerida';
    }
    await atualizarArvore(mud);
    renderResultado(ordenados);
    renderArvore();
  } catch (e) {
    alvo.replaceChildren(el('p', { class: 'sub' }, e.message));
  } finally {
    $('btn-identificar').disabled = false;
  }
}

function cartaoEspecie(e, extra) {
  const sinais = el('ul', {}, ...e.sinais.map((s) => el('li', {}, el('label', {}, el('input', { type: 'checkbox' }), s))));
  return el('div', {},
    el('div', { class: 'nome' }, e.nome, ' ', el('span', { class: 'cient' }, e.cientifico)),
    e.ameacada ? el('div', { class: 'ameacada' }, `⚠ ${e.situacao}`) : null,
    extra,
    el('div', { class: 'sub' }, 'Confira os sinais:'),
    sinais,
    el('a', { href: `https://www.inaturalist.org/taxa/search?q=${encodeURIComponent(e.cientifico)}`, target: '_blank', rel: 'noopener' }, 'Fotos no iNaturalist'),
    el('div', {},
      el('button', { class: 'btn pequeno primario', onclick: () => escolher(e.id, 'confirmada') }, 'Confirmar'),
      ' ',
      el('button', { class: 'btn pequeno', onclick: () => escolher(e.id, 'sugerida') }, 'Deixar como sugestão')));
}

function renderResultado(ordenados) {
  const alvo = $('resultado');
  if (!ordenados.length) {
    alvo.replaceChildren(el('p', { class: 'sub' }, 'O Pl@ntNet não reconheceu. Tente fotos de folha, flor ou fruto bem de perto.'));
    return;
  }
  const cartoes = ordenados.slice(0, 6).map((c) => {
    const pct = `${Math.round(c.score * 100)}%`;
    const cab = el('div', { class: 'sub' }, `${c.cientifico} · ${pct}`,
      c.nomes_populares?.length ? ` · ${c.nomes_populares.slice(0, 2).join(', ')}` : '');
    if (c.nivel === 'especie') {
      return el('div', { class: 'cand especie' }, cartaoEspecie(estado.guia.porId.get(c.especieId), cab));
    }
    if (c.nivel === 'genero') {
      const opcoes = [c.especieId, ...c.parecidas].filter(Boolean).map((id) => estado.guia.porId.get(id));
      return el('div', { class: 'cand genero' },
        el('div', { class: 'nome' }, 'Gênero do guia: ', el('span', { class: 'cient' }, c.cientifico)), cab,
        el('div', { class: 'sub' }, 'Pode ser:'),
        ...opcoes.map((e) => el('button', { class: 'btn pequeno', onclick: () => mostrarEspecie(e.id) }, e.nome)));
    }
    return el('div', { class: 'cand fora' }, el('div', { class: 'nome' }, 'Fora da lista do guia'), cab);
  });
  alvo.replaceChildren(...cartoes);
}

function mostrarEspecie(id) {
  const e = estado.guia.porId.get(id);
  $('resultado').prepend(el('div', { class: 'cand especie' }, cartaoEspecie(e, null)));
}

async function escolher(especieId, status) {
  await atualizarArvore({ especie_id: especieId, status });
  avisar(status === 'confirmada' ? 'Identificação confirmada.' : 'Marcada como sugestão.');
  renderArvore();
}

// --- Lista de árvores -------------------------------------------------------------------------
async function renderListaArvores() {
  const arvores = await armazem.listarArvores();
  if (!arvores.length) {
    $('lista-arvores').replaceChildren(el('p', { class: 'sub' }, 'Nenhuma árvore ainda.'));
    return;
  }
  const itens = [];
  for (const a of arvores) {
    const { mini, n } = await miniaturaDa(a.uid);
    const data = (a.atualizada_em || '').slice(0, 10).split('-').reverse().join('/');
    itens.push(itemArvore(a, mini, `${n} foto(s) · ${data}${a.alterada ? ' · não enviada' : ''}`, () => abrirArvore(a.uid)));
  }
  $('lista-arvores').replaceChildren(...itens);
}

// --- Envio ------------------------------------------------------------------------------------
async function pendentes() {
  return selecionarPendentes(await armazem.listarArvores(), await armazem.listarFotos());
}

async function atualizarBadge() {
  const p = await pendentes();
  const n = p.fotos.length + p.arvores.filter((a) => !p.fotos.some((f) => f.arvore_uid === a.uid)).length;
  $('badge-pend').hidden = !n;
  $('badge-pend').textContent = n;
}

async function renderEnviar() {
  const p = await pendentes();
  $('pendentes').textContent = p.arvores.length
    ? `${p.arvores.length} árvore(s) e ${p.fotos.length} foto(s) para enviar.`
    : 'Nada pendente — tudo já foi enviado.';
  $('btn-compartilhar').disabled = !p.arvores.length;
  $('btn-zip').disabled = !p.arvores.length;
  $('confirmar-envio').hidden = !estado.enviando;
  if (navigator.storage?.estimate) {
    const { usage, quota } = await navigator.storage.estimate();
    $('espaco').textContent = `Usando ${(usage / 1e6).toFixed(1)} MB de ${(quota / 1e9).toFixed(1)} GB disponíveis.`;
  }
}

async function compartilhar() {
  const p = await pendentes();
  if (!p.arvores.length) return;
  const manifesto = montarManifesto(p.arvores, p.fotos);
  const arquivos = arquivosParaCompartilhar(manifesto, p.fotos);
  if (!navigator.canShare?.({ files: arquivos })) {
    avisar('Este navegador não compartilha arquivos. Use “Baixar .zip”.');
    return;
  }
  try {
    await navigator.share({ files: arquivos, title: manifesto.nome });
    estado.enviando = p;
    renderEnviar();
  } catch (e) {
    if (e.name !== 'AbortError') avisar(`Falhou ao compartilhar: ${e.message}. Tente “Baixar .zip”.`);
  }
}

async function baixarZip() {
  const p = await pendentes();
  if (!p.arvores.length) return;
  const manifesto = montarManifesto(p.arvores, p.fotos);
  const zip = await montarZip(arquivosParaCompartilhar(manifesto, p.fotos));
  const url = URL.createObjectURL(zip);
  const a = el('a', { href: url, download: manifesto.nome.replace('.txt', '.zip') });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
  estado.enviando = p;
  renderEnviar();
}

async function marcarEnviado() {
  const p = estado.enviando;
  if (!p) return;
  for (const f of p.fotos) await armazem.salvarFoto({ ...f, enviada: true });
  for (const a of p.arvores) {
    const atual = await armazem.lerArvore(a.uid);
    // Só desmarca se nada mudou depois de montar o pacote.
    if (atual && atual.atualizada_em === a.atualizada_em) await armazem.salvarArvore({ ...atual, alterada: false });
  }
  estado.enviando = null;
  await atualizarBadge();
  renderEnviar();
  avisar('Marcado como enviado.');
}

async function liberarEspaco() {
  const enviadas = (await armazem.listarFotos()).filter((f) => f.enviada && f.blob);
  if (!enviadas.length) return avisar('Nenhuma foto enviada ocupando espaço.');
  if (!confirm(`Apagar do celular ${enviadas.length} foto(s) já enviadas? As miniaturas ficam.`)) return;
  for (const f of enviadas) await armazem.salvarFoto({ ...f, blob: null });
  renderEnviar();
  avisar('Espaço liberado.');
}

// --- Início -----------------------------------------------------------------------------------
async function iniciar() {
  estado.guia = await carregarGuia();
  $('versao').textContent = `Versão ${VERSAO} · ${estado.guia.especies.length} espécies no guia`;
  $('dominio').textContent = location.host || 'alexcfarias.github.io';
  $('cfg-chave').value = config.chave;
  $('cfg-raio').value = config.raio;

  document.querySelectorAll('.abas button').forEach((b) => b.addEventListener('click', () => irPara(b.dataset.vista)));
  $('btn-nova').addEventListener('click', novaArvore);
  $('btn-fechar').addEventListener('click', () => { estado.atual = null; renderColetar(); });
  $('camera').addEventListener('change', async (ev) => { await adicionarFotos([...ev.target.files], true); ev.target.value = ''; });
  $('galeria').addEventListener('change', async (ev) => { await adicionarFotos([...ev.target.files], false); ev.target.value = ''; });
  $('btn-identificar').addEventListener('click', rodarIdentificacao);
  $('sel-especie').addEventListener('change', async (ev) => {
    const id = ev.target.value || null;
    await atualizarArvore({ especie_id: id, status: id ? 'confirmada' : 'a_identificar' });
    renderArvore();
  });
  $('obs').addEventListener('change', (ev) => atualizarArvore({ observacoes: ev.target.value }));
  $('etiquetas').addEventListener('change', (ev) => atualizarArvore({ etiquetas: ev.target.value }));
  $('btn-excluir').addEventListener('click', async () => {
    if (!confirm('Excluir esta árvore e as fotos dela do celular? O que já foi enviado continua no computador.')) return;
    await armazem.excluirArvore(estado.atual);
    estado.atual = null;
    await atualizarBadge();
    renderColetar();
  });
  $('btn-compartilhar').addEventListener('click', compartilhar);
  $('btn-zip').addEventListener('click', baixarZip);
  $('btn-marcar').addEventListener('click', marcarEnviado);
  $('btn-nao-marcar').addEventListener('click', () => { estado.enviando = null; renderEnviar(); });
  $('btn-liberar').addEventListener('click', liberarEspaco);
  $('btn-salvar-cfg').addEventListener('click', () => {
    localStorage.setItem('plantnet_chave', $('cfg-chave').value.trim());
    localStorage.setItem('raio_mesma', String(Math.min(50, Math.max(2, Number($('cfg-raio').value) || 8))));
    avisar('Ajustes salvos.');
  });

  navigator.storage?.persist?.();
  iniciarGps();
  await atualizarBadge();
  renderColetar();
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js');
}

iniciar().catch((e) => avisar(`Erro ao iniciar: ${e.message}`, 10000));
