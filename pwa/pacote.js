/**
 * pacote.js — monta o pacote que vai para o computador (contrato em docs/FORMATO-PACOTE.md):
 * manifesto `arvores-AAAAMMDD-HHMMSS.txt` (JSON) + fotos `<uid>.jpg`, soltos (para compartilhar)
 * ou dentro de um .zip sem compressão (JPEG já é comprimido).
 */
export const FORMATO = 'arvores-flamengo/1';

function carimbo(d = new Date()) {
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`;
}

/** Árvores alteradas ou com foto pendente + fotos pendentes (com o arquivo ainda no celular). */
export function selecionarPendentes(arvores, fotos) {
  const fotosPend = fotos.filter((f) => !f.enviada && f.blob);
  const comFoto = new Set(fotosPend.map((f) => f.arvore_uid));
  const arvoresPend = arvores.filter((a) => a.alterada || comFoto.has(a.uid));
  return { arvores: arvoresPend, fotos: fotosPend };
}

export function montarManifesto(arvores, fotos) {
  const nome = `arvores-${carimbo()}.txt`;
  const manifesto = {
    formato: FORMATO,
    gerado_em: new Date().toISOString(),
    arvores: arvores.map((a) => ({
      uid: a.uid, especie_id: a.especie_id || null, status: a.status, lat: a.lat, lon: a.lon,
      precisao: a.precisao, observacoes: a.observacoes || null, etiquetas: a.etiquetas || null,
      criada_em: a.criada_em, atualizada_em: a.atualizada_em, identificacoes: a.identificacoes || [],
    })),
    fotos: fotos.map((f) => ({
      uid: f.uid, arvore_uid: f.arvore_uid, arquivo: `${f.uid}.jpg`, parte: f.parte, tirada_em: f.tirada_em,
      lat: f.lat, lon: f.lon, precisao: f.precisao, direcao: f.direcao,
    })),
  };
  return { nome, texto: JSON.stringify(manifesto, null, 1) };
}

export function arquivosParaCompartilhar(manifesto, fotos) {
  return [
    new File([manifesto.texto], manifesto.nome, { type: 'text/plain' }),
    ...fotos.map((f) => new File([f.blob], `${f.uid}.jpg`, { type: 'image/jpeg' })),
  ];
}

// --- .zip (método STORE) --------------------------------------------------------------------
const TABELA_CRC = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

function crc32(bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) c = TABELA_CRC[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function dataDos(d) {
  return {
    hora: (d.getHours() << 11) | (d.getMinutes() << 5) | Math.floor(d.getSeconds() / 2),
    dia: ((d.getFullYear() - 1980) << 9) | ((d.getMonth() + 1) << 5) | d.getDate(),
  };
}

/** arquivos: [File] → Blob application/zip */
export async function montarZip(arquivos) {
  const enc = new TextEncoder();
  const partes = [];
  const central = [];
  let deslocamento = 0;
  const { hora, dia } = dataDos(new Date());
  for (const arq of arquivos) {
    const dados = new Uint8Array(await arq.arrayBuffer());
    const nome = enc.encode(arq.name);
    const crc = crc32(dados);
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true);
    local.setUint16(4, 20, true);
    local.setUint16(6, 0x0800, true); // nomes em UTF-8
    local.setUint16(8, 0, true); // STORE
    local.setUint16(10, hora, true);
    local.setUint16(12, dia, true);
    local.setUint32(14, crc, true);
    local.setUint32(18, dados.length, true);
    local.setUint32(22, dados.length, true);
    local.setUint16(26, nome.length, true);
    local.setUint16(28, 0, true);
    partes.push(local, nome, dados);

    const cen = new DataView(new ArrayBuffer(46));
    cen.setUint32(0, 0x02014b50, true);
    cen.setUint16(4, 20, true);
    cen.setUint16(6, 20, true);
    cen.setUint16(8, 0x0800, true);
    cen.setUint16(10, 0, true);
    cen.setUint16(12, hora, true);
    cen.setUint16(14, dia, true);
    cen.setUint32(16, crc, true);
    cen.setUint32(20, dados.length, true);
    cen.setUint32(24, dados.length, true);
    cen.setUint16(28, nome.length, true);
    cen.setUint32(42, deslocamento, true);
    central.push(cen, nome);
    deslocamento += 30 + nome.length + dados.length;
  }
  const tamCentral = central.reduce((s, p) => s + p.byteLength, 0);
  const fim = new DataView(new ArrayBuffer(22));
  fim.setUint32(0, 0x06054b50, true);
  fim.setUint16(8, arquivos.length, true);
  fim.setUint16(10, arquivos.length, true);
  fim.setUint32(12, tamCentral, true);
  fim.setUint32(16, deslocamento, true);
  return new Blob([...partes, ...central, fim], { type: 'application/zip' });
}
