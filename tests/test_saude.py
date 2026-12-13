"""Testes do diagnostico de saude exibido na HUD."""

import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import saude as s  # noqa: E402


class Saude(unittest.TestCase):
    def setUp(self):
        s._CACHE.update(em=0.0, dados=None)

    def tearDown(self):
        s._CACHE.update(em=0.0, dados=None)

    def test_ffmpeg_usa_o_path(self):
        with patch("jarvis.saude.shutil.which", return_value=r"C:\ffmpeg.exe"):
            self.assertEqual(s._ffmpeg(), r"C:\ffmpeg.exe")

    def test_ffmpeg_cai_no_encontro_da_hud(self):
        with patch("jarvis.saude.shutil.which", return_value=None), patch(
            "jarvis.saude.encontrar_ffmpeg_hud", return_value=r"C:\winget\ffmpeg.exe"
        ):
            self.assertEqual(s._ffmpeg(), r"C:\winget\ffmpeg.exe")

    def test_token_e_credenciais_por_caminho(self):
        with patch("jarvis.saude.os.path.exists", return_value=True):
            self.assertTrue(s._token_gmail())
            self.assertTrue(s._credenciais_gmail())
        with patch("jarvis.saude.os.path.exists", return_value=False):
            self.assertFalse(s._token_gmail())
            self.assertFalse(s._credenciais_gmail())

    def test_resumo_com_falhas(self):
        with patch("jarvis.saude._ffmpeg", return_value=None), patch(
            "jarvis.saude._token_gmail", return_value=False
        ), patch("jarvis.saude._credenciais_gmail", return_value=False), patch.object(
            s, "CHAVE_GEMINI", ""
        ), patch.object(s, "CHAVE_GROQ", ""), patch.object(s, "CHAVE_OPENROUTER", ""):
            dados = s.resumo(forcar=True)
        self.assertFalse(dados["ok"])
        self.assertIn("FFmpeg ausente", dados["falhas"])
        self.assertIn("Gmail sem autorizacao", dados["falhas"])
        self.assertIn("Nenhuma chave de modelo", dados["falhas"])
        self.assertEqual(dados["chaves"], {"gemini": False, "groq": False, "openrouter": False})

    def test_resumo_com_tudo_pronto(self):
        with patch("jarvis.saude._ffmpeg", return_value=r"C:\ffmpeg.exe"), patch(
            "jarvis.saude._token_gmail", return_value=True
        ), patch("jarvis.saude._credenciais_gmail", return_value=True), patch.object(
            s, "CHAVE_GEMINI", "x"
        ), patch.object(s, "CHAVE_GROQ", "y"), patch.object(
            s, "CHAVE_OPENROUTER", ""
        ), patch.dict(
            s.mic_diagnostico, {"dispositivo": "Mic", "ativo": True, "nivel": 12.34}, clear=False
        ):
            dados = s.resumo(forcar=True)
        self.assertTrue(dados["ok"])
        self.assertEqual(dados["falhas"], [])
        self.assertEqual(dados["microfone"]["dispositivo"], "Mic")
        self.assertEqual(dados["microfone"]["nivel"], 12.3)
        self.assertEqual(dados["ffmpeg"], r"C:\ffmpeg.exe")

    def test_resumo_usa_cache(self):
        with patch("jarvis.saude._ffmpeg", return_value=r"C:\ffmpeg.exe"), patch(
            "jarvis.saude._token_gmail", return_value=True
        ), patch("jarvis.saude._credenciais_gmail", return_value=True), patch.object(
            s, "CHAVE_GEMINI", "x"
        ):
            primeiro = s.resumo()
            segundo = s.resumo()
        self.assertIs(primeiro, segundo)

    def test_forcar_ignora_cache(self):
        s._CACHE.update(em=9e9, dados={"ok": True})
        with patch("jarvis.saude._ffmpeg", return_value=None), patch(
            "jarvis.saude._token_gmail", return_value=False
        ), patch.object(s, "CHAVE_GEMINI", ""), patch.object(
            s, "CHAVE_GROQ", ""
        ), patch.object(s, "CHAVE_OPENROUTER", ""):
            dados = s.resumo(forcar=True)
        self.assertFalse(dados["ok"])


if __name__ == "__main__":
    unittest.main()
