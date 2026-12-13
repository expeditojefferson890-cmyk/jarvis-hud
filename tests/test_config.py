"""Testes de configuracao: caminhos, logging e leitura do .env sem expor valores."""

import logging
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import config as c  # noqa: E402


class Caminhos(unittest.TestCase):
    def test_raiz_e_a_pasta_do_projeto(self):
        self.assertTrue(os.path.exists(os.path.join(c.PASTA_BASE, "hud_jarvis.py")))
        self.assertEqual(os.path.basename(c.PASTA_PACOTE), "jarvis")

    def test_constantes_de_voz(self):
        self.assertEqual(c.VOZ, "pt-BR-AntonioNeural")
        self.assertTrue(c.VERSAO)


class Log(unittest.TestCase):
    def test_configurar_log_e_idempotente(self):
        logger = logging.getLogger("jarvis")
        antes = len(logger.handlers)
        self.assertIs(c.configurar_log(), logger)
        self.assertEqual(len(logger.handlers), antes)


class CarregarEnv(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp(prefix="jarvis_env_")
        self.env = os.path.join(self.pasta, ".env")
        self.antes = dict(os.environ)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.antes)
        for nome in os.listdir(self.pasta):
            os.unlink(os.path.join(self.pasta, nome))
        os.rmdir(self.pasta)

    def test_le_variaveis_e_ignora_comentarios(self):
        with open(self.env, "w", encoding="utf-8") as arquivo:
            arquivo.write(
                "# comentario\n\nCHAVE_TESTE=valor\nASPAS=\"com aspas\"\nOUTRA='simples'\n"
            )
        os.environ.pop("CHAVE_TESTE", None)
        os.environ.pop("ASPAS", None)
        os.environ.pop("OUTRA", None)
        with patch.object(c, "CAMINHO_ENV", self.env):
            self.assertTrue(c.carregar_env())
        self.assertEqual(os.environ["CHAVE_TESTE"], "valor")
        self.assertEqual(os.environ["ASPAS"], "com aspas")
        self.assertEqual(os.environ["OUTRA"], "simples")

    def test_variavel_existente_tem_prioridade(self):
        with open(self.env, "w", encoding="utf-8") as arquivo:
            arquivo.write("CHAVE_TESTE=do_arquivo\n")
        os.environ["CHAVE_TESTE"] = "do_sistema"
        with patch.object(c, "CAMINHO_ENV", self.env):
            c.carregar_env()
        self.assertEqual(os.environ["CHAVE_TESTE"], "do_sistema")

    def test_sem_arquivo_retorna_false(self):
        with patch.object(c, "CAMINHO_ENV", os.path.join(self.pasta, "nao_existe")), patch(
            "jarvis.config.os.path.exists", return_value=False
        ):
            self.assertFalse(c.carregar_env())

    def test_cai_no_env_da_raiz(self):
        with open(os.path.join(self.pasta, ".env"), "w", encoding="utf-8") as arquivo:
            arquivo.write("CHAVE_RAIZ=ok\n")
        os.environ.pop("CHAVE_RAIZ", None)
        with patch.object(c, "PASTA_BASE", self.pasta), patch.object(
            c, "CAMINHO_ENV", os.path.join(self.pasta, "nao_existe")
        ):
            self.assertTrue(c.carregar_env())
        self.assertEqual(os.environ["CHAVE_RAIZ"], "ok")


if __name__ == "__main__":
    unittest.main()
