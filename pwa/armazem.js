/**
 * armazem.js — IndexedDB do celular: árvores e fotos ainda não liberadas.
 * arvores: {uid, especie_id, status, lat, lon, precisao, observacoes, etiquetas, criada_em, atualizada_em,
 *           identificacoes: [{motor, em, candidatos}], alterada}
 * fotos:   {uid, arvore_uid, blob|null, mini (dataURL), parte, tirada_em, lat, lon, precisao, direcao, enviada}
 */
const NOME = 'arvores-flamengo';
let dbPromise = null;

function abrir() {
  if (dbPromise) return dbPromise;
  dbPromise = new Promise((ok, erro) => {
    const req = indexedDB.open(NOME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      db.createObjectStore('arvores', { keyPath: 'uid' });
      const fotos = db.createObjectStore('fotos', { keyPath: 'uid' });
      fotos.createIndex('arvore', 'arvore_uid');
    };
    req.onsuccess = () => ok(req.result);
    req.onerror = () => erro(req.error);
  });
  return dbPromise;
}

function promessa(req) {
  return new Promise((ok, erro) => {
    req.onsuccess = () => ok(req.result);
    req.onerror = () => erro(req.error);
  });
}

async function loja(nome, modo = 'readonly') {
  const db = await abrir();
  return db.transaction(nome, modo).objectStore(nome);
}

export async function salvarArvore(a) {
  return promessa((await loja('arvores', 'readwrite')).put(a));
}
export async function lerArvore(uid) {
  return promessa((await loja('arvores')).get(uid));
}
export async function listarArvores() {
  const todas = await promessa((await loja('arvores')).getAll());
  return todas.sort((a, b) => (b.atualizada_em || '').localeCompare(a.atualizada_em || ''));
}
export async function excluirArvore(uid) {
  for (const f of await fotosDaArvore(uid)) await excluirFoto(f.uid);
  return promessa((await loja('arvores', 'readwrite')).delete(uid));
}

export async function salvarFoto(f) {
  return promessa((await loja('fotos', 'readwrite')).put(f));
}
export async function excluirFoto(uid) {
  return promessa((await loja('fotos', 'readwrite')).delete(uid));
}
export async function fotosDaArvore(uid) {
  const l = await loja('fotos');
  const fotos = await promessa(l.index('arvore').getAll(uid));
  return fotos.sort((a, b) => a.tirada_em.localeCompare(b.tirada_em));
}
export async function listarFotos() {
  return promessa((await loja('fotos')).getAll());
}
