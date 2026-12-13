"""Testes do estado compartilhado e da ponte com a janela nativa."""

import os
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import estado as e  # noqa: E402


class Status(unittest.TestCase):
    def setUp(self):
        self.original = dict(e.estado)

    def tearDown(self):
        e.estado.clear()
        e.estado.update(self.original)

    def test_definir_status(self):
        e.definir_status("OUVINDO")
        self.assertEqual(e.estado["status"], "OUVINDO")


class Janela(unittest.TestCase):
    def tearDown(self):
        e.definir_janela(None)

    def test_publicar_sem_janela_nao_faz_nada(self):
        e.definir_janela(None)
        e.publicar("atualizar", {"x": 1})

    def test_publicar_chama_javascript(self):
        janela = Mock()
        e.definir_janela(janela)
        e.publicar("atualizar", {"x": 1})
        janela.evaluate_js.assert_called_once_with('window.atualizar({"x": 1})')

    def test_publicar_sem_dados(self):
        janela = Mock()
        e.definir_janela(janela)
        e.publicar("limpar")
        janela.evaluate_js.assert_called_once_with("window.limpar({})")

    def test_falha_da_janela_nao_quebra(self):
        janela = Mock()
        janela.evaluate_js.side_effect = RuntimeError("janela morta")
        e.definir_janela(janela)
        e.publicar("atualizar", {})


if __name__ == "__main__":
    unittest.main()
