import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'pc'))

import acervo  # noqa: E402
from nucleo import (FORMATO_PACOTE, candidatos_plantnet, carregar_especies, casar_nome,  # noqa: E402
                    distancia_m, montar_indice, normalizar_nome, ordenar_candidatos, validar_manifesto)

ESPECIES = carregar_especies()
INDICE = montar_indice(ESPECIES)


class TestCasamento(unittest.TestCase):
    def test_normaliza_hibrido_e_acento(self):
        self.assertEqual(normalizar_nome('Erythrina × fluminensis'), 'erythrina fluminensis')
        self.assertEqual(normalizar_nome('Libidibia ferrea var. leiostachya'), 'libidibia ferrea leiostachya')

    def test_especie_exata(self):
        self.assertEqual(casar_nome('Paubrasilia echinata', INDICE)[:2], ('especie', 'pau-brasil'))

    def test_sinonimo(self):
        self.assertEqual(casar_nome('Caesalpinia echinata', INDICE)[:2], ('especie', 'pau-brasil'))
        self.assertEqual(casar_nome('Vachellia seyal', INDICE)[:2], ('especie', 'pique-de-gazela'))
        self.assertEqual(casar_nome('Hibiscus tiliaceus', INDICE)[:2], ('especie', 'algodoeiro-da-praia'))

    def test_genero_com_grupo(self):
        nivel, eid, parecidas = casar_nome('Ficus benjamina', INDICE)
        self.assertEqual((nivel, eid), ('genero', 'figueiras'))
        self.assertIn('gameleira-grande', parecidas)

    def test_genero_sem_grupo(self):
        nivel, eid, parecidas = casar_nome('Erythrina crista-galli', INDICE)
        self.assertEqual((nivel, eid), ('genero', None))
        self.assertEqual(set(parecidas), {'mulungu-do-litoral', 'mulungu-hibrido'})

    def test_fora(self):
        self.assertEqual(casar_nome('Mangifera indica', INDICE)[0], 'fora')
        self.assertEqual(casar_nome('', INDICE)[0], 'fora')

    def test_ordem_guia_primeiro(self):
        cands = [{'cientifico': 'Mangifera indica', 'score': 0.6},
                 {'cientifico': 'Ficus elastica', 'score': 0.3},
                 {'cientifico': 'Bombax ceiba', 'score': 0.1}]
        ordem = [c['cientifico'] for c in ordenar_candidatos(cands, INDICE)]
        self.assertEqual(ordem, ['Bombax ceiba', 'Ficus elastica', 'Mangifera indica'])

    def test_resposta_plantnet(self):
        r = {'results': [{'score': 0.8, 'species': {'scientificNameWithoutAuthor': 'Bombax ceiba',
                                                     'commonNames': ['Paineira-vermelha'],
                                                     'family': {'scientificNameWithoutAuthor': 'Malvaceae'}}}]}
        self.assertEqual(candidatos_plantnet(r), [{'cientifico': 'Bombax ceiba', 'score': 0.8,
                                                   'nomes_populares': ['Paineira-vermelha'], 'familia': 'Malvaceae'}])
        self.assertEqual(candidatos_plantnet({}), [])

    def test_especies_json_coerente(self):
        ids = [e['id'] for e in ESPECIES]
        self.assertEqual(len(ids), len(set(ids)))
        for e in ESPECIES:
            self.assertTrue(e['nome'] and e['cientifico'] and e['sinais'], e['id'])


class TestDistancia(unittest.TestCase):
    def test_um_grau_de_latitude(self):
        self.assertAlmostEqual(distancia_m(-22.93, -43.17, -21.93, -43.17), 111195, delta=50)

    def test_proximos(self):
        self.assertLess(distancia_m(-22.93, -43.17, -22.93005, -43.17), 6)


def manifesto(arvores, fotos):
    return {'formato': FORMATO_PACOTE, 'gerado_em': '2027-01-10T12:00:00Z', 'arvores': arvores, 'fotos': fotos}


ARV = {'uid': 'a1', 'especie_id': 'pau-brasil', 'status': 'confirmada', 'lat': -22.93, 'lon': -43.17,
       'precisao': 5, 'criada_em': '2027-01-10T10:00:00Z', 'atualizada_em': '2027-01-10T10:05:00Z',
       'identificacoes': [{'motor': 'plantnet', 'em': '2027-01-10T10:04:00Z',
                           'candidatos': [{'cientifico': 'Paubrasilia echinata', 'score': 0.9}]}]}
FOTO = {'uid': 'f1', 'arvore_uid': 'a1', 'arquivo': 'f1.jpg', 'parte': 'tronco', 'tirada_em': '2027-01-10T10:01:00Z',
        'lat': -22.93, 'lon': -43.17, 'precisao': 5}


class TestImportacao(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = acervo.conectar(':memory:')
        acervo.iniciar(self.conn, ESPECIES)
        self.fotos = Path(self.tmp.name) / 'fotos'

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def importar(self, m, fotos):
        return acervo.importar_manifesto(self.conn, m, fotos.get, self.fotos, 'p.txt', json.dumps(m).encode())

    def test_importa_e_e_idempotente(self):
        m = manifesto([ARV], [FOTO])
        r = self.importar(m, {'f1.jpg': b'jpeg-1'})
        self.assertEqual((r['arvores_novas'], r['fotos_novas']), (1, 1))
        self.assertTrue((self.fotos / '2027' / '01' / 'f1.jpg').exists())
        self.assertTrue(self.importar(m, {'f1.jpg': b'jpeg-1'})['pulado'])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM identificacoes').fetchone()[0], 1)

    def test_foto_faltando_nao_registra_pacote(self):
        m = manifesto([ARV], [FOTO])
        r = self.importar(m, {})
        self.assertEqual(r['fotos_faltando'], ['f1.jpg'])
        r2 = self.importar(m, {'f1.jpg': b'jpeg-1'})
        self.assertFalse(r2['pulado'])
        self.assertEqual(r2['fotos_novas'], 1)

    def test_versao_mais_recente_vence(self):
        self.importar(manifesto([ARV], []), {})
        velha = {**ARV, 'especie_id': 'aroeira', 'atualizada_em': '2027-01-09T00:00:00Z'}
        self.importar(manifesto([velha], []), {})
        self.assertEqual(self.conn.execute('SELECT especie_id FROM arvores').fetchone()[0], 'pau-brasil')
        nova = {**ARV, 'especie_id': 'aroeira', 'atualizada_em': '2027-02-01T00:00:00Z'}
        self.assertEqual(self.importar(manifesto([nova], []), {})['arvores_atualizadas'], 1)
        self.assertEqual(self.conn.execute('SELECT especie_id FROM arvores').fetchone()[0], 'aroeira')

    def test_mesma_foto_com_outro_uid_e_repetida(self):
        self.importar(manifesto([ARV], [FOTO]), {'f1.jpg': b'x'})
        outra = {**FOTO, 'uid': 'f2', 'arquivo': 'f2.jpg'}
        r = self.importar(manifesto([ARV], [outra]), {'f2.jpg': b'x'})
        self.assertEqual(r['fotos_repetidas'], 1)

    def test_especie_desconhecida_vira_a_identificar(self):
        a = {**ARV, 'especie_id': 'inexistente', 'identificacoes': []}
        self.importar(manifesto([a], []), {})
        self.assertEqual(tuple(self.conn.execute('SELECT especie_id, status FROM arvores').fetchone()),
                         (None, 'a_identificar'))

    def test_manifesto_invalido(self):
        self.assertTrue(validar_manifesto({'formato': 'outro'}))
        ruim = manifesto([ARV], [{**FOTO, 'arvore_uid': 'zz'}])
        self.assertTrue(any('não está no manifesto' in e for e in validar_manifesto(ruim)))
        travessia = manifesto([ARV], [{**FOTO, 'arquivo': '../x.jpg'}])
        self.assertTrue(validar_manifesto(travessia))

    def test_zip(self):
        m = manifesto([ARV], [FOTO])
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('arvores-20270110-120000.txt', json.dumps(m))
            z.writestr('f1.jpg', b'jpeg')
        r = acervo.importar_zip(self.conn, buf.getvalue(), self.fotos, 'p.zip')
        self.assertEqual(r[0]['fotos_novas'], 1)

    def test_pasta(self):
        pasta = Path(self.tmp.name) / 'drive'
        pasta.mkdir()
        (pasta / 'arvores-20270110-120000.txt').write_text(json.dumps(manifesto([ARV], [FOTO])), encoding='utf-8')
        (pasta / 'f1.jpg').write_bytes(b'jpeg')
        r = acervo.importar_pasta(self.conn, pasta, self.fotos)
        self.assertEqual(r[0]['fotos_novas'], 1)
        self.assertTrue(acervo.importar_pasta(self.conn, pasta, self.fotos)[0]['pulado'])


if __name__ == '__main__':
    unittest.main()
