"""Persistencia da conversa em SQLite (memoria.db).

Roda com: python -m unittest discover -s tests -v
"""

import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import memoria as h  # noqa: E402


class MemoriaSQLite(unittest.TestCase):
    def setUp(self):
        self.arquivo = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.arquivo.close()
        self.original = h.CAMINHO_MEMORIA
        h.CAMINHO_MEMORIA = self.arquivo.name
        h.historico.clear()

    def tearDown(self):
        h.CAMINHO_MEMORIA = self.original
        h.historico.clear()
        try:
            os.unlink(self.arquivo.name)
        except OSError:
            pass

    def test_grava_e_recupera(self):
        h.registrar_historico("bom dia", "bom dia, senhor")
        recuperado = h.carregar_historico()
        self.assertEqual(
            [x["content"] for x in recuperado], ["bom dia", "bom dia, senhor"]
        )
        self.assertEqual(recuperado[0]["role"], "user")
        self.assertEqual(recuperado[1]["role"], "assistant")

    def test_memoria_viva_mantem_apenas_quatro_falas(self):
        for i in range(5):
            h.registrar_historico(f"pergunta {i}", f"resposta {i}")
        self.assertEqual(len(h.historico), 4)

    def test_disco_mantem_vinte_falas(self):
        for i in range(15):
            h.registrar_historico(f"pergunta {i}", f"resposta {i}")
        conexao = sqlite3.connect(self.arquivo.name)
        total = conexao.execute("SELECT COUNT(*) FROM historico").fetchone()[0]
        conexao.close()
        self.assertEqual(total, 20)

    def test_arquivo_corrompido_nao_quebra(self):
        with open(self.arquivo.name, "wb") as alvo:
            alvo.write(b"isto nao e um banco sqlite")
        self.assertEqual(h.carregar_historico(), [])


class CacheRespostas(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="jarvis_cache_")
        self.audio = os.path.join(self.base, "audio")
        self.cache_audio = os.path.join(self.audio, "cache")
        os.makedirs(self.audio, exist_ok=True)
        self.original = {
            "CAMINHO_CACHE": h.CAMINHO_CACHE,
            "PASTA_AUDIO": h.PASTA_AUDIO,
            "PASTA_CACHE_AUDIO": h.PASTA_CACHE_AUDIO,
        }
        h.CAMINHO_CACHE = os.path.join(self.base, "cache.json")
        h.PASTA_AUDIO = self.audio
        h.PASTA_CACHE_AUDIO = self.cache_audio
        self.cache_original = h.cache_respostas
        h.cache_respostas = {}

    def tearDown(self):
        h.CAMINHO_CACHE = self.original["CAMINHO_CACHE"]
        h.PASTA_AUDIO = self.original["PASTA_AUDIO"]
        h.PASTA_CACHE_AUDIO = self.original["PASTA_CACHE_AUDIO"]
        h.cache_respostas = self.cache_original
        for pasta, _, nomes in os.walk(self.base, topdown=False):
            for nome in nomes:
                os.unlink(os.path.join(pasta, nome))
            os.rmdir(pasta)

    def _criar_audio(self, nome="x.mp3"):
        caminho = os.path.join(self.audio, nome)
        with open(caminho, "wb") as arquivo:
            arquivo.write(b"mp3")
        return caminho

    def test_cache_inexistente_vira_vazio(self):
        h.carregar_cache()
        self.assertEqual(h.cache_respostas, {})

    def test_salvar_e_recarregar(self):
        h.cache_respostas = {"a": {"resposta": "oi", "audio": "/audio/cache/a.mp3"}}
        h.salvar_cache()
        h.cache_respostas = {}
        h.carregar_cache()
        self.assertEqual(h.cache_respostas["a"]["resposta"], "oi")

    def test_falha_ao_salvar_nao_quebra(self):
        with patch("builtins.open", side_effect=OSError("disco cheio")):
            h.salvar_cache()

    def test_guardar_cache_copia_o_audio(self):
        self._criar_audio()
        h.guardar_cache("chave", "resposta", "/audio/x.mp3")
        item = h.cache_respostas["chave"]
        self.assertEqual(item["resposta"], "resposta")
        self.assertTrue(item["audio"].startswith("/audio/cache/"))
        nome = item["audio"].rsplit("/", 1)[-1]
        self.assertTrue(os.path.exists(os.path.join(self.cache_audio, nome)))

    def test_guardar_cache_sem_origem_ignora(self):
        h.guardar_cache("chave", "resposta", "/audio/nao_existe.mp3")
        self.assertNotIn("chave", h.cache_respostas)

    def test_cache_respeita_limite_de_cem(self):
        for indice in range(100):
            h.cache_respostas[f"antiga{indice}"] = {
                "resposta": "x",
                "audio": f"/audio/cache/antiga{indice}.mp3",
            }
        self._criar_audio()
        h.guardar_cache("nova", "resposta", "/audio/x.mp3")
        self.assertLessEqual(len(h.cache_respostas), 100)
        self.assertIn("nova", h.cache_respostas)
        self.assertNotIn("antiga0", h.cache_respostas)


if __name__ == "__main__":
    unittest.main()
