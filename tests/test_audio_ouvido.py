"""Testes do ouvido local e da wake word, sem microfone e sem rede."""

import os
import sys
import threading
import types
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import audio as a  # noqa: E402


class PontuacaoDaWakeWord(unittest.TestCase):
    def test_predicao_normal(self):
        self.assertAlmostEqual(a.pontuar_wake_word({"hey_jarvis": 0.87}), 0.87)

    def test_predicao_vazia(self):
        self.assertEqual(a.pontuar_wake_word({}), 0.0)

    def test_none_retorna_zero(self):
        self.assertEqual(a.pontuar_wake_word(None), 0.0)

    def test_valor_invalido_retorna_zero(self):
        self.assertEqual(a.pontuar_wake_word({"hey_jarvis": "abc"}), 0.0)

    def test_valor_none_retorna_zero(self):
        self.assertEqual(a.pontuar_wake_word({"hey_jarvis": None}), 0.0)


class PrevisaoDaWakeWord(unittest.TestCase):
    def test_usa_assinatura_com_patience(self):
        class Modelo:
            def predict(self, audio, patience=None, threshold=None):
                assert patience == {"hey_jarvis": 3}
                return {"hey_jarvis": 0.9}

        audio = np.array([10, -10], dtype=np.int16)
        self.assertAlmostEqual(a.prever_wake_word(Modelo(), audio), 0.9)

    def test_cai_para_assinatura_antiga_no_typeerror(self):
        class ModeloAntigo:
            def predict(self, audio):
                return {"hey_jarvis": 0.42}

        audio = np.array([10, -10], dtype=np.int16)
        self.assertAlmostEqual(a.prever_wake_word(ModeloAntigo(), audio), 0.42)

    def test_erro_generico_retorna_zero(self):
        class ModeloQuebrado:
            def predict(self, *args, **kwargs):
                raise RuntimeError("quebrou")

        audio = np.array([10, -10], dtype=np.int16)
        self.assertEqual(a.prever_wake_word(ModeloQuebrado(), audio), 0.0)

    def test_erro_na_assinatura_antiga_retorna_zero(self):
        class ModeloAntigoQuebrado:
            def predict(self, audio):
                raise RuntimeError("quebrou")

        audio = np.array([10, -10], dtype=np.int16)
        self.assertEqual(a.prever_wake_word(ModeloAntigoQuebrado(), audio), 0.0)


class OuvidoComDependenciaAusente(unittest.TestCase):
    def tearDown(self):
        a.mic_diagnostico["ativo"] = False

    @staticmethod
    def _modulos_leves(quebrar_oww=False):
        """Modulos falsos: evita o custo de importar Whisper e openWakeWord."""
        faster = types.ModuleType("faster_whisper")
        faster.WhisperModel = object
        oww = types.ModuleType("openwakeword.model")
        if quebrar_oww:

            class ModeloQuebrado:
                def __init__(self, *args, **kwargs):
                    raise RuntimeError("sem modelo")

            oww.Model = ModeloQuebrado
        else:
            oww.Model = object
        pacote = types.ModuleType("openwakeword")
        pacote.model = oww
        return {
            "faster_whisper": faster,
            "openwakeword": pacote,
            "openwakeword.model": oww,
        }

    def test_sem_faster_whisper_retorna_cedo(self):
        with patch.dict(sys.modules, {"faster_whisper": None}):
            a.ouvir_local_loop()
        self.assertFalse(a.mic_diagnostico["ativo"])

    def test_sem_openwakeword_retorna_cedo(self):
        modulos = self._modulos_leves()
        modulos["openwakeword.model"] = None
        with patch.dict(sys.modules, modulos):
            a.ouvir_local_loop()
        self.assertFalse(a.mic_diagnostico["ativo"])

    def test_sem_ffmpeg_retorna_cedo(self):
        with patch.dict(sys.modules, self._modulos_leves()), patch(
            "jarvis.audio.encontrar_ffmpeg_hud", return_value=None
        ):
            a.ouvir_local_loop()
        self.assertFalse(a.mic_diagnostico["ativo"])

    def test_sem_microfone_retorna_cedo(self):
        with patch.dict(sys.modules, self._modulos_leves()), patch(
            "jarvis.audio.encontrar_ffmpeg_hud", return_value="ffmpeg"
        ), patch("jarvis.audio.encontrar_microfone_hud", return_value=None):
            a.ouvir_local_loop()
        self.assertFalse(a.mic_diagnostico["ativo"])

    def test_openwakeword_falha_retorna_cedo(self):
        with patch.dict(sys.modules, self._modulos_leves(quebrar_oww=True)), patch(
            "jarvis.audio.encontrar_ffmpeg_hud", return_value="ffmpeg"
        ), patch("jarvis.audio.encontrar_microfone_hud", return_value="mic"):
            a.ouvir_local_loop()
        self.assertFalse(a.mic_diagnostico["ativo"])


class InicioDoOuvido(unittest.TestCase):
    def tearDown(self):
        a.mic_diagnostico["ativo"] = False

    def test_excecao_nao_derruba_e_marca_inativo(self):
        a.mic_diagnostico["ativo"] = True
        with patch(
            "jarvis.audio.ouvir_local_loop", side_effect=RuntimeError("parou")
        ):
            a.iniciar_ouvido()
        self.assertFalse(a.mic_diagnostico["ativo"])

    def test_sucesso_executa_o_laco(self):
        chamadas = []
        with patch(
            "jarvis.audio.ouvir_local_loop", side_effect=lambda: chamadas.append(1)
        ):
            a.iniciar_ouvido()
        self.assertEqual(chamadas, [1])


class ParadaDoWorkerTts(unittest.TestCase):
    def tearDown(self):
        a.tts_encerrando[0] = False
        with a.trava_tts:
            a.tts_estados.clear()

    def test_encerrar_envia_sinal_e_espera_fila(self):
        class FilaFalsa:
            def __init__(self):
                self.enviados = []

            def put(self, item):
                self.enviados.append(item)

            def join(self):
                pass

        fila = FilaFalsa()
        with patch("jarvis.audio.fila_tts", fila):
            a.encerrar_worker_tts()
        self.assertTrue(a.tts_encerrando[0])
        self.assertEqual(fila.enviados, [None])

    def test_worker_descarta_frase_quando_encerrando(self):
        a.tts_encerrando[0] = True
        thread = threading.Thread(target=a.worker_tts, daemon=True)
        thread.start()
        try:
            url = a.agendar_tts("Ola")
            chave = url.rsplit("/", 1)[1]
            registrado = a.tts_estados[chave]
            self.assertTrue(registrado["pronto"].wait(2))
            self.assertEqual(registrado["dados"], b"")
        finally:
            a.fila_tts.put(None)
            a.fila_tts.join()
            thread.join(2)


if __name__ == "__main__":
    unittest.main()
