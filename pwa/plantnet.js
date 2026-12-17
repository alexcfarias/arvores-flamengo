/**
 * plantnet.js — identificação pela API do Pl@ntNet (https://my.plantnet.org).
 * A chave fica só neste celular (localStorage). No painel do Pl@ntNet, o domínio do app
 * (alexcfarias.github.io) precisa estar em "Authorized domains", senão o navegador bloqueia a chamada.
 */
const URL_API = 'https://my-api.plantnet.org/v2/identify/all';
export const ORGAO = { inteira: 'habit', folha: 'leaf', flor: 'flower', fruto: 'fruit', tronco: 'bark', outra: 'auto' };

/** Reduz para no máximo `lado` px, respeitando a orientação EXIF. */
export async function reduzir(blob, lado = 1280, qualidade = 0.85) {
  const bmp = await createImageBitmap(blob, { imageOrientation: 'from-image' });
  const escala = Math.min(1, lado / Math.max(bmp.width, bmp.height));
  const c = document.createElement('canvas');
  c.width = Math.round(bmp.width * escala);
  c.height = Math.round(bmp.height * escala);
  c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
  bmp.close?.();
  return new Promise((ok) => c.toBlob(ok, 'image/jpeg', qualidade));
}

/** Até 5 fotos, uma de cada parte primeiro (mesma regra do computador). */
export function escolherFotos(fotos, maximo = 5) {
  const escolhidas = [];
  const vistas = new Set();
  for (const f of fotos) if (!vistas.has(f.parte)) { escolhidas.push(f); vistas.add(f.parte); }
  for (const f of fotos) if (!escolhidas.includes(f)) escolhidas.push(f);
  return escolhidas.slice(0, maximo);
}

export async function identificar(fotos, chave) {
  const usar = escolherFotos(fotos.filter((f) => f.blob));
  if (!usar.length) throw new Error('As fotos desta árvore já saíram do celular; identifique no computador.');
  const form = new FormData();
  for (const f of usar) {
    form.append('images', await reduzir(f.blob), `${f.uid}.jpg`);
    form.append('organs', ORGAO[f.parte] || 'auto');
  }
  const url = `${URL_API}?api-key=${encodeURIComponent(chave)}&lang=pt&nb-results=10&include-related-images=false`;
  let r;
  try {
    r = await fetch(url, { method: 'POST', body: form });
  } catch (e) {
    throw new Error('Sem resposta do Pl@ntNet. Confira a internet e se o domínio do app está autorizado na sua conta Pl@ntNet.');
  }
  if (r.status === 404) return [];
  if (r.status === 401 || r.status === 403) throw new Error('Chave do Pl@ntNet recusada. Confira em Ajustes.');
  if (r.status === 429) throw new Error('Cota diária do Pl@ntNet esgotada. Tente amanhã ou identifique no computador.');
  if (!r.ok) throw new Error(`Pl@ntNet respondeu ${r.status}.`);
  const dados = await r.json();
  return (dados.results || []).map((x) => ({
    cientifico: x.species?.scientificNameWithoutAuthor || x.species?.scientificName || '',
    score: Number(x.score) || 0,
    nomes_populares: x.species?.commonNames || [],
    familia: x.species?.family?.scientificNameWithoutAuthor || '',
  }));
}
