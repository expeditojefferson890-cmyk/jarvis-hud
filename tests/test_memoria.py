"""Persistencia da conversa em SQLite (memoria.db).

Roda com: python -m unittest discover -s tests -v
"""

import os
import sqlite3
import sys
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
