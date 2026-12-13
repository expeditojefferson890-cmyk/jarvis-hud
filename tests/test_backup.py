"""Testes do backup seguro: o codigo entra, os segredos ficam fora."""

import os
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backup as b  # noqa: E402


class Exclusao(unittest.TestCase):
    def test_segredos_ficam_fora(self):
        for caminho in (
            ".env",
            ".env.local",
            "meu_projeto_ia 02/.env",
            "credentials.json",
            "meu_projeto_ia 02/token.json",
            "memoria.db",
            "hud_cache.json",
            "certificado.pem",
            "chave.key",
            "app.pfx",
        ):
            self.assertTrue(b.deve_excluir(caminho), caminho)

    def test_lixo_e_gerados_ficam_fora(self):
        for caminho in (
            "logs/hud.log",
            "hud_audio/resposta.mp3",
            "jarvis/__pycache__/config.cpython-312.pyc",
            "backups/jarvis_backup_1.zip",
            "legado/painel.py",
            ".coverage",
            ".ruff_cache/x",
        ):
            self.assertTrue(b.deve_excluir(caminho), caminho)

    def test_codigo_entra(self):
        for caminho in (
            "jarvis/config.py",
            "hud_jarvis.py",
            "tests/test_backup.py",
            "README.md",
            "meu_projeto_ia 02/gerenciador_emails.py",
        ):
            self.assertFalse(b.deve_excluir(caminho), caminho)

    def test_git_depende_da_opcao(self):
        self.assertTrue(b.deve_excluir(".git/config"))
        self.assertFalse(b.deve_excluir(".git/config", com_historico=True))


class CriarBackup(unittest.TestCase):
    def setUp(self):
        self.raiz = tempfile.mkdtemp(prefix="jarvis_raiz_")
        self.destino = tempfile.mkdtemp(prefix="jarvis_destino_")
        self._criar("app.py", "print('oi')")
        self._criar("sub/mod.py", "x = 1")
        self._criar("README.md", "# projeto")
        self._criar(".env", "SEGREDO=1")
        self._criar("credentials.json", "{}")
        self._criar("logs/hud.log", "log")
        self._criar("__pycache__/x.pyc", "bytecode")
        self._criar(".git/config", "[core]")

    def tearDown(self):
        for base in (self.raiz, self.destino):
            for pasta, _, nomes in os.walk(base, topdown=False):
                for nome in nomes:
                    os.unlink(os.path.join(pasta, nome))
                os.rmdir(pasta)

    def _criar(self, relativo, conteudo):
        caminho = os.path.join(self.raiz, relativo)
        os.makedirs(os.path.dirname(caminho) or self.raiz, exist_ok=True)
        with open(caminho, "w", encoding="utf-8") as arquivo:
            arquivo.write(conteudo)

    def test_backup_exclui_segredos_e_lixo(self):
        caminho, estatisticas = b.criar_backup(self.destino, raiz=self.raiz)
        self.assertTrue(os.path.exists(caminho))
        self.assertEqual(estatisticas["arquivos"], 3)
        with zipfile.ZipFile(caminho) as pacote:
            nomes = pacote.namelist()
            self.assertIn("app.py", nomes)
            self.assertIn("sub/mod.py", nomes)
            self.assertIn("README.md", nomes)
            self.assertIn("LEIA-ME_BACKUP.txt", nomes)
            for proibido in (".env", "credentials.json", "logs/hud.log", "__pycache__/x.pyc"):
                self.assertNotIn(proibido, nomes)
            self.assertIsNone(pacote.testzip())

    def test_com_historico_inclui_git(self):
        caminho, _ = b.criar_backup(
            self.destino, com_historico=True, raiz=self.raiz
        )
        with zipfile.ZipFile(caminho) as pacote:
            self.assertIn(".git/config", pacote.namelist())

    def test_destino_padrao_e_criado(self):
        raiz = tempfile.mkdtemp(prefix="jarvis_raiz2_")
        try:
            self._criar_em(raiz, "a.txt", "conteudo")
            caminho, _ = b.criar_backup(raiz=raiz)
            self.assertTrue(caminho.startswith(os.path.join(raiz, "backups")))
        finally:
            for pasta, _, nomes in os.walk(raiz, topdown=False):
                for nome in nomes:
                    os.unlink(os.path.join(pasta, nome))
                os.rmdir(pasta)

    def _criar_em(self, raiz, relativo, conteudo):
        caminho = os.path.join(raiz, relativo)
        with open(caminho, "w", encoding="utf-8") as arquivo:
            arquivo.write(conteudo)

    def test_main_informa_o_caminho(self):
        with patch(
            "backup.criar_backup",
            return_value=("C:\\backup.zip", {"arquivos": 3, "bytes": 1024 * 1024}),
        ) as criar, patch("sys.argv", ["backup.py"]):
            self.assertEqual(b.main(), 0)
        criar.assert_called_once_with(None, False)


if __name__ == "__main__":
    unittest.main()
