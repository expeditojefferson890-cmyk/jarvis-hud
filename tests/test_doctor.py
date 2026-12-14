"""Testes do diagnostico (doctor.py), sem abrir microfone nem tocar no Gmail."""

import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import doctor as d  # noqa: E402


class BaseDoctor(unittest.TestCase):
    def setUp(self):
        d.FALHAS.clear()
        d.AVISOS.clear()


class Marcacao(BaseDoctor):
    def test_ok_nao_registra_falha(self):
        d.marcar(True, "tudo certo")
        self.assertEqual((d.FALHAS, d.AVISOS), ([], []))

    def test_falha_critica(self):
        d.marcar(False, "quebrou")
        self.assertEqual(d.FALHAS, ["quebrou"])

    def test_aviso_nao_critico(self):
        d.marcar(False, "detalhe", critico=False)
        self.assertEqual(d.AVISOS, ["detalhe"])


class Checagens(BaseDoctor):
    def test_python_atual(self):
        d.checar_python()
        self.assertEqual(d.FALHAS, [])

    def test_pacotes_presentes(self):
        with patch("doctor.importlib.import_module"):
            d.checar_pacotes()
        self.assertEqual(d.FALHAS, [])

    def test_pacote_ausente(self):
        def importar(nome):
            if nome == "flask":
                raise ImportError("ausente")

        with patch("doctor.importlib.import_module", side_effect=importar):
            d.checar_pacotes()
        self.assertTrue(any("Flask" in falha for falha in d.FALHAS))

    def test_ffmpeg_presente(self):
        with patch("doctor.shutil.which", return_value=r"C:\ffmpeg.exe"):
            self.assertEqual(d.checar_ffmpeg(), r"C:\ffmpeg.exe")

    def test_ffmpeg_ausente(self):
        with patch("doctor.shutil.which", return_value=None):
            self.assertIsNone(d.checar_ffmpeg())
        self.assertTrue(any("FFmpeg" in falha for falha in d.FALHAS))

    def test_porta_livre(self):
        d.checar_porta()
        self.assertEqual(d.FALHAS, [])

    def test_credenciais_e_variaveis(self):
        ambiente = {
            "GEMINI_API_KEY": "x",
            "GROQ_API_KEY": "y",
            "OPENROUTER_API_KEY": "z",
            "GMAIL_EMAIL": "a@b.com",
        }
        with patch("doctor.os.path.exists", return_value=True), patch.dict(
            os.environ, ambiente, clear=True
        ):
            d.checar_credenciais()
        self.assertEqual(d.FALHAS, [])

    def test_credenciais_ausentes(self):
        with patch("doctor.os.path.exists", return_value=False), patch.dict(
            os.environ, {}, clear=True
        ):
            d.checar_credenciais()
        self.assertTrue(any("credentials.json" in falha for falha in d.FALHAS))

    def test_gmail_nao_testado_sem_rede(self):
        d.checar_gmail(False)
        self.assertEqual((d.FALHAS, d.AVISOS), ([], []))

    def test_microfone_sem_ffmpeg(self):
        d.checar_microfone(None)
        self.assertEqual(d.FALHAS, [])

    def test_microfone_encontrado(self):
        with patch("jarvis.audio.encontrar_microfone_hud", return_value="Mic"):
            d.checar_microfone(r"C:\ffmpeg.exe")
        self.assertEqual(d.FALHAS, [])

    def test_microfone_com_erro(self):
        with patch(
            "jarvis.audio.encontrar_microfone_hud", side_effect=RuntimeError("falhou")
        ):
            d.checar_microfone(r"C:\ffmpeg.exe")
        self.assertEqual(d.FALHAS, [])

    def test_gestos_presentes(self):
        d.checar_gestos()
        self.assertEqual(d.AVISOS, [])

    def test_gestos_ausentes_viram_aviso(self):
        with patch("doctor.os.path.isfile", return_value=False):
            d.checar_gestos()
        self.assertTrue(any("gestos" in aviso for aviso in d.AVISOS))

    def test_camera_fora_do_windows_avisa(self):
        with patch("doctor.os.name", "posix"):
            d.checar_camera()
        self.assertEqual(d.FALHAS, [])
        self.assertTrue(any("camera" in aviso for aviso in d.AVISOS))

    def test_camera_encontrada(self):
        concluido = type("R", (), {"stdout": "USB2.0 HD UVC WebCam\n"})()
        with patch("doctor.subprocess.run", return_value=concluido):
            d.checar_camera()
        self.assertEqual(d.AVISOS, [])

    def test_camera_com_erro_nao_falha(self):
        with patch("doctor.subprocess.run", side_effect=OSError("sem powershell")):
            d.checar_camera()
        self.assertEqual(d.FALHAS, [])
        self.assertTrue(any("camera" in aviso for aviso in d.AVISOS))


class Principal(BaseDoctor):
    def test_main_sem_falhas(self):
        with patch("doctor.checar_python"), patch("doctor.checar_pacotes"), patch(
            "doctor.checar_ffmpeg", return_value=r"C:\ffmpeg.exe"
        ), patch("doctor.checar_credenciais"), patch("doctor.checar_porta"), patch(
            "doctor.checar_microfone"
        ), patch("doctor.checar_camera"), patch("doctor.checar_gestos"), patch(
            "doctor.checar_gmail"
        ), patch("sys.argv", ["doctor.py"]):
            self.assertEqual(d.main(), 0)

    def test_main_com_falha(self):
        def falhar():
            d.FALHAS.append("falhou")

        with patch("doctor.checar_python", side_effect=falhar), patch(
            "doctor.checar_pacotes"
        ), patch("doctor.checar_ffmpeg", return_value=None), patch(
            "doctor.checar_credenciais"
        ), patch("doctor.checar_porta"), patch("doctor.checar_microfone"), patch(
            "doctor.checar_camera"
        ), patch("doctor.checar_gestos"), patch("doctor.checar_gmail"), patch(
            "sys.argv", ["doctor.py"]
        ):
            self.assertEqual(d.main(), 1)


if __name__ == "__main__":
    unittest.main()
