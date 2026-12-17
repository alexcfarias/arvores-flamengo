# Árvores do Parque do Flamengo

Fotografa, localiza e identifica as árvores do Parque do Flamengo. Tem duas partes:

- **`pwa/`** — app do celular (HTML/JS puro, instalável): câmera, GPS e bússola, "é a mesma árvore?",
  identificação pelo Pl@ntNet filtrada pela lista do guia, envio ao computador. Publicado no GitHub Pages.
- **`pc/`** — app do computador (Flask + SQLite): acervo, mapa, busca, fichas de árvore e espécie,
  identificação, importação dos pacotes do celular, exportação CSV/GeoJSON.

A lista de espécies (`pwa/especies.json`) vem do guia *Árvores do Parque do Flamengo — guia de espécies e
bibliografia* e é usada pelos dois lados. Plano e opções: doc "App Árvores do Parque do Flamengo — plano e opções".

## Primeira configuração

1. **Chave do Pl@ntNet** — crie uma conta gratuita em <https://my.plantnet.org>, gere a chave da API e,
   em *Authorized domains*, inclua `alexcfarias.github.io` (sem isso o navegador do celular bloqueia a chamada).
   - No celular: aba **Ajustes** do app.
   - No computador: salve a chave em `data/plantnet_key.txt` (ou na variável `PLANTNET_API_KEY`).
2. **Google Drive para computador** — instale e crie uma pasta, ex.: `G:\Meu Drive\Arvores`.
3. **App do computador** — dê dois cliques em `run.bat`. Abre em <http://127.0.0.1:5050>.
4. **Publicar o app do celular** — crie o repositório no GitHub, envie este projeto e, em
   *Settings → Pages*, escolha *GitHub Actions*. O workflow `.github/workflows/pages.yml` publica a pasta `pwa/`.
5. **Instalar no celular** — abra o endereço do Pages no Chrome e toque em *Adicionar à tela inicial*.
   Permita câmera e localização.

## Uso no parque

1. **Coletar → Nova árvore aqui** (ou toque numa árvore da lista "por perto" — a menos de 8 m, é
   provavelmente a mesma).
2. Escolha a parte (árvore inteira, folha, tronco, flor, fruto) e **Fotografar**. Fotos de partes
   diferentes melhoram muito a identificação.
3. **Identificar com Pl@ntNet**: as espécies do guia aparecem primeiro, com os sinais de campo para
   conferir. **Confirmar** ou **Deixar como sugestão**.
4. Em casa: **Enviar → Compartilhar (Google Drive)** e escolha a pasta das árvores. Depois, no
   computador, **Importar → Importar da pasta**. Volte ao celular e toque em *Sim, marcar como enviado*.
5. De vez em quando, **Enviar → Apagar do celular as fotos já enviadas** para liberar espaço.

Sem Drive, use **Baixar .zip** e importe o arquivo pela tela *Importar* (cabo USB ou e-mail).

## Onde ficam os dados no computador

`data/` (fora do git): `arvores.db` (SQLite), `fotos/AAAA/MM/<uid>.jpg` (originais), `miniaturas/`.
Para backup, copie a pasta `data/` inteira. Variáveis: `ARVORES_DATA_DIR` (outra pasta de dados),
`REF_FOTOS_DIR` (fotos de referência do guia; padrão `D:\Projetos\Arvores Parque do Flamengo\Fotos`),
`IMPORT_DIR`, `PLANTNET_API_KEY`, `PORT`.

## Testes

```
.venv\Scripts\python -m unittest discover -s tests
```

A regra de casamento de nomes existe em Python (`pc/nucleo.py`, testada) e em JS (`pwa/guia.js`) — mude
as duas juntas. O formato do pacote está em `docs/FORMATO-PACOTE.md`.

## Próximas etapas (do plano)

- Segunda opinião do Claude quando os dois primeiros candidatos estiverem próximos.
- Setores do parque desenhados no mapa (busca por lugar com nome).
- Catálogo do computador descendo para o celular ("árvores registradas por perto" mesmo após trocar de aparelho).
- Montagens: panorâmicas (OpenCV), árvore ao longo do ano e passeio por setor (ffmpeg).
