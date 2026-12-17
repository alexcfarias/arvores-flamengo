// Mapa do acervo (Leaflet). pontos: [{id, lat, lon, status, nome, n_fotos, capa, url}]
const CENTRO_PARQUE = [-22.9300, -43.1730];
const COR_STATUS = { a_identificar: '#adb5bd', sugerida: '#fd7e14', confirmada: '#198754' };

function desenharMapa(elId, pontos, opcoes = {}) {
  const el = document.getElementById(elId);
  if (!el) return null;
  const mapa = L.map(el).setView(opcoes.centro || CENTRO_PARQUE, opcoes.zoom || 15);
  const ruas = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 20, maxNativeZoom: 19, attribution: '© OpenStreetMap',
  }).addTo(mapa);
  const satelite = L.tileLayer(
    'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
      maxZoom: 20, maxNativeZoom: 19, attribution: 'Imagem © Esri',
    });
  L.control.layers({ 'Mapa': ruas, 'Satélite': satelite }).addTo(mapa);

  const grupo = L.featureGroup();
  for (const p of pontos) {
    const m = L.circleMarker([p.lat, p.lon], {
      radius: 7, weight: 2, color: '#fff', fillColor: COR_STATUS[p.status] || '#6c757d', fillOpacity: 0.95,
    });
    const div = document.createElement('div');
    const a = document.createElement('a');
    a.href = p.url;
    a.textContent = p.nome;
    a.className = 'fw-semibold';
    div.appendChild(a);
    div.appendChild(document.createElement('br'));
    div.appendChild(document.createTextNode(`${p.n_fotos} foto(s)`));
    if (p.capa) {
      const img = document.createElement('img');
      img.src = p.capa;
      img.className = 'd-block mt-1 rounded';
      img.style.maxWidth = '160px';
      div.appendChild(img);
    }
    m.bindPopup(div);
    grupo.addLayer(m);
  }
  grupo.addTo(mapa);
  if (pontos.length > 1) mapa.fitBounds(grupo.getBounds().pad(0.2), { maxZoom: 18 });
  else if (pontos.length === 1) mapa.setView([pontos[0].lat, pontos[0].lon], opcoes.zoomUm || 18);
  return mapa;
}
