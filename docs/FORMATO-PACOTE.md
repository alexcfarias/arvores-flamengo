# Formato do pacote celular → computador

Contrato entre o app do celular (`pwa/pacote.js`) e o importador do computador (`pc/acervo.py`).
Mudou um lado, mude o outro e suba `formato`.

## Arquivos

- Manifesto: `arvores-AAAAMMDD-HHMMSS.txt` — JSON em UTF-8 (extensão `.txt` porque o
  compartilhamento de arquivos do Chrome Android não aceita `.json` nem `.zip`).
- Fotos: `<uid da foto>.jpg`, o arquivo original da câmera, sem recompressão.
- Os dois chegam soltos na mesma pasta (compartilhados para o Google Drive) ou dentro de um
  `.zip` sem compressão (botão "Baixar .zip").

## Manifesto

```json
{
  "formato": "arvores-flamengo/1",
  "gerado_em": "2027-01-10T15:02:11.000Z",
  "arvores": [{
    "uid": "uuid", "especie_id": "pau-brasil" | null,
    "status": "a_identificar" | "sugerida" | "confirmada",
    "lat": -22.93, "lon": -43.17, "precisao": 6.0,
    "observacoes": "texto" | null, "etiquetas": "florida, ninho" | null,
    "criada_em": "ISO-8601 UTC", "atualizada_em": "ISO-8601 UTC",
    "identificacoes": [{"motor": "plantnet", "em": "ISO-8601",
                        "candidatos": [{"cientifico": "...", "score": 0.81, "nomes_populares": [], "familia": "..."}]}]
  }],
  "fotos": [{
    "uid": "uuid", "arvore_uid": "uuid", "arquivo": "<uid>.jpg",
    "parte": "inteira" | "folha" | "tronco" | "flor" | "fruto" | "outra",
    "tirada_em": "ISO-8601 UTC", "lat": -22.93, "lon": -43.17, "precisao": 6.0, "direcao": 270
  }]
}
```

`especie_id` é o `id` de `pwa/especies.json`. Coordenadas em graus decimais (WGS-84), precisão em
metros, direção da bússola em graus (0 = norte), `null` quando o celular não informou.

## Regras do importador

- Pacote com o mesmo conteúdo já importado é pulado. Pacote com foto ainda ausente (o Drive não
  terminou de sincronizar) é importado em parte e **não** é registrado: importar de novo completa.
- Árvore casa pelo `uid`; se já existe, a versão com `atualizada_em` mais recente vence.
- Foto casa pelo `uid` e pelo SHA-256 do arquivo (a mesma imagem nunca entra duas vezes).
- `especie_id` desconhecido vira `null` (a identificar).
- O celular só manda uma árvore de novo se ela mudou ou ganhou foto nova.
