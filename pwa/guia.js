/**
 * guia.js — lista de espécies do guia e casamento dos nomes do Pl@ntNet com ela.
 * Mesma regra de pc/nucleo.py (testada lá); mudou aqui, mude lá também.
 */
const NIVEL_ORDEM = { especie: 0, genero: 1, fora: 2 };
const PALAVRAS_IGNORADAS = new Set(['x', 'subsp', 'var', 'f', 'spp', 'sp']);

export function normalizarNome(nome) {
  if (!nome) return '';
  return String(nome)
    .normalize('NFKD').replace(/[̀-ͯ]/g, '')
    .toLowerCase().replace(/×/g, ' ').replace(/\./g, ' ')
    .split(/\s+/).filter((p) => p && !PALAVRAS_IGNORADAS.has(p)).join(' ');
}

function binomio(nome) {
  return normalizarNome(nome).split(' ').slice(0, 2).join(' ');
}

export function montarIndice(especies) {
  const porBinomio = new Map();
  const porGenero = new Map();
  const grupo = (g) => {
    if (!porGenero.has(g)) porGenero.set(g, { grupo: null, ids: [] });
    return porGenero.get(g);
  };
  for (const e of especies) {
    if (e.genero) {
      grupo(normalizarNome(e.cientifico).split(' ')[0]).grupo = e.id;
      continue;
    }
    for (const nome of [e.cientifico, ...(e.sinonimos || [])]) {
      const b = binomio(nome);
      if (b.split(' ').length === 2 && !porBinomio.has(b)) porBinomio.set(b, e.id);
      const g = b.split(' ')[0];
      if (g) {
        const gr = grupo(g);
        if (!gr.ids.includes(e.id)) gr.ids.push(e.id);
      }
    }
  }
  return { porBinomio, porGenero };
}

export function casarNome(cientifico, indice) {
  const b = binomio(cientifico);
  if (!b) return { nivel: 'fora', especieId: null, parecidas: [] };
  if (indice.porBinomio.has(b)) return { nivel: 'especie', especieId: indice.porBinomio.get(b), parecidas: [] };
  const g = indice.porGenero.get(b.split(' ')[0]);
  if (g) return { nivel: 'genero', especieId: g.grupo, parecidas: [...g.ids] };
  return { nivel: 'fora', especieId: null, parecidas: [] };
}

export function ordenarCandidatos(candidatos, indice) {
  return candidatos
    .map((c) => ({ ...c, ...casarNome(c.cientifico, indice) }))
    .sort((a, b) => (NIVEL_ORDEM[a.nivel] - NIVEL_ORDEM[b.nivel]) || ((b.score || 0) - (a.score || 0)));
}

let cache = null;
export async function carregarGuia() {
  if (cache) return cache;
  const r = await fetch('./especies.json');
  const dados = await r.json();
  const especies = dados.especies;
  cache = { especies, porId: new Map(especies.map((e) => [e.id, e])), indice: montarIndice(especies) };
  return cache;
}
