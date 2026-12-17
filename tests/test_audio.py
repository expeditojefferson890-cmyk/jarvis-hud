"""Testes das funcoes de audio que nao dependem de microfone nem de rede."""

import io
import os
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import audio as a  # noqa: E402


class ComandoComJarvis(unittest.TestCase):
    def test_wake_word_simples(self):
        self.assertEqual(a.comando_com_jarvis("Jarvis, que horas são?"), "que horas são")

    def test_wake_word_com_hey(self):
        self.assertEqual(a.comando_com_jarvis("hey jarvis abra a porta"), "abra a porta")

    def test_variacao_javes(self):
        self.assertEqual(a.comando_com_jarvis("Javes, tudo bem?"), "tudo bem")

    def test_sem_wake_word_retorna_none(self):
        self.assertIsNone(a.comando_com_jarvis("que horas são"))

    def test_apenas_wake_word_retorna_vazio(self):
        self.assertEqual(a.comando_com_jarvis("Jarvis"), "")


class BlocosDeAudio(unittest.TestCase):
    def test_le_bloco_completo(self):
        self.assertEqual(a.ler_bloco_ouvidor(io.BytesIO(b"abcd"), 4), b"abcd")

    def test_le_bloco_parcial(self):
        self.assertEqual(a.ler_bloco_ouvidor(io.BytesIO(b"abcdef"), 3), b"abc")

    def test_fim_do_fluxo_gera_eof(self):
        with self.assertRaises(EOFError):
            a.ler_bloco_ouvidor(io.BytesIO(b""), 4)

    def test_le_em_partes_ate_completar(self):
        class FluxoCurto:
            def __init__(self):
                self.partes = [b"ab", b"cd", b""]

            def read(self, tamanho):
                return self.partes.pop(0)

        self.assertEqual(a.ler_bloco_ouvidor(FluxoCurto(), 4), b"abcd")


class NormalizacaoDePico(unittest.TestCase):
    def test_silencio_nao_muda(self):
        zeros = np.zeros(8, dtype=np.int16)
        resultado = a.normalizar_pico(zeros)
        self.assertTrue(np.array_equal(resultado, zeros))

    def test_volume_baixo_recebe_ganho(self):
        resultado = a.normalizar_pico(np.array([100, -100], dtype=np.int16))
        self.assertEqual(resultado.tolist(), [600, -600])

    def test_volume_alto_nao_estoura(self):
        resultado = a.normalizar_pico(np.array([20000, -20000], dtype=np.int16))
        self.assertEqual(int(resultado.max()), 20000)

    def test_offset_dc_e_removido(self):
        resultado = a.normalizar_pico(np.full(8, 1000, dtype=np.int16))
        self.assertTrue(np.all(resultado == 0))

    def test_ruido_abaixo_do_piso_nao_e_amplificado(self):
        entrada = np.array([10, -10], dtype=np.int16)
        resultado = a.normalizar_pico(entrada)
        self.assertEqual(resultado.tolist(), [10, -10])

    def test_bloco_vazio(self):
        resultado = a.normalizar_pico(np.array([], dtype=np.int16))
        self.assertEqual(resultado.size, 0)


class FiltroPassaAlta(unittest.TestCase):
    def test_remove_componente_continua(self):
        filtro = a.FiltroPassaAlta()
        bloco = np.full(1600, 2000, dtype=np.int16)
        saida = filtro.processar(bloco)
        self.assertLess(abs(int(saida[-1])), 5)

    def test_preserva_fala_em_frequencia_media(self):
        filtro = a.FiltroPassaAlta()
        t = np.arange(1600) / a.TAXA_OUVIDO
        sinal = np.rint(5000 * np.sin(2 * np.pi * 1000 * t)).astype(np.int16)
        saida = filtro.processar(sinal)
        rms_saida = float(np.sqrt(np.mean(saida[800:].astype(np.float64) ** 2)))
        self.assertGreater(rms_saida, 5000 / np.sqrt(2) * 0.85)

    def test_reset_limpa_estado(self):
        filtro = a.FiltroPassaAlta()
        filtro.processar(np.full(16, 3000, dtype=np.int16))
        filtro.reset()
        self.assertEqual(filtro.processar(np.zeros(4, dtype=np.int16)).tolist(), [0, 0, 0, 0])

    def test_bloco_vazio(self):
        filtro = a.FiltroPassaAlta()
        self.assertEqual(filtro.processar(np.array([], dtype=np.int16)).size, 0)


class RuidoELimiares(unittest.TestCase):
    def test_ruido_inicial(self):
        self.assertEqual(a.atualizar_ruido(None, 120.0), 120.0)
        self.assertEqual(a.atualizar_ruido(None, 99999.0), a.RUIDO_MAXIMO)

    def test_ruido_media_movel(self):
        self.assertAlmostEqual(a.atualizar_ruido(100.0, 200.0, suavizacao=0.5), 150.0)

    def test_ruido_negativo_vira_zero(self):
        self.assertEqual(a.atualizar_ruido(10.0, -50.0, suavizacao=1.0), 0.0)

    def test_limiar_fala_nunca_abaixo_do_base(self):
        self.assertEqual(a.limiar_fala_adaptativo(50.0), a.LIMIAR_FALA)

    def test_limiar_fala_sobe_com_ruido(self):
        self.assertEqual(a.limiar_fala_adaptativo(500.0), 1500.0)

    def test_limiar_fala_respeita_teto(self):
        self.assertEqual(a.limiar_fala_adaptativo(99999.0), a.RUIDO_MAXIMO)

    def test_limiar_interrupcao(self):
        self.assertEqual(a.limiar_interrupcao_adaptativo(400.0), a.LIMIAR_INTERRUPCAO)
        self.assertEqual(a.limiar_interrupcao_adaptativo(2000.0), 10000.0)
        self.assertEqual(a.limiar_interrupcao_adaptativo(99999.0), 20000.0)


class NormalizacaoDaFala(unittest.TestCase):
    def test_vazio_retorna_vazio(self):
        self.assertEqual(a.normalizar_fala(np.array([], dtype=np.float32)).size, 0)

    def test_silencio_absoluto_nao_muda(self):
        zeros = np.zeros(10, dtype=np.float32)
        self.assertTrue(np.all(a.normalizar_fala(zeros) == 0))

    def test_fala_baixa_chega_ao_alvo(self):
        t = np.arange(1600) / 16000
        sinal = (0.04 * np.sin(2 * np.pi * 300 * t)).astype(np.float32)
        saida = a.normalizar_fala(sinal)
        rms = float(np.sqrt(np.mean(saida ** 2)))
        self.assertAlmostEqual(rms, a.RMS_ALVO_WHISPER, places=2)

    def test_fala_alta_e_limitada_pelo_pico(self):
        t = np.arange(1600) / 16000
        sinal = np.sin(2 * np.pi * 300 * t).astype(np.float32)
        saida = a.normalizar_fala(sinal)
        self.assertLessEqual(float(np.max(np.abs(saida))), 0.95)
        self.assertLessEqual(float(np.sqrt(np.mean(saida ** 2))), 0.95)

    def test_ganho_maximo_respeitado(self):
        sinal = np.array([0.001, -0.001] * 50, dtype=np.float32)
        saida = a.normalizar_fala(sinal, ganho_maximo=2.0)
        self.assertLessEqual(float(np.max(np.abs(saida))), 0.0021)


class Transcricao(unittest.TestCase):
    def test_audio_vazio_retorna_vazio(self):
        self.assertEqual(a.transcrever_frase(object(), [np.array([], dtype=np.int16)]), "")

    def test_modelo_transcreve(self):
        modelo = types.SimpleNamespace(
            transcribe=lambda *args, **kwargs: (
                [types.SimpleNamespace(text="bom dia"), types.SimpleNamespace(text="senhor")],
                None,
            )
        )
        pedaco = np.array([1000, -1000], dtype=np.int16)
        self.assertEqual(a.transcrever_frase(modelo, [pedaco]), "bom dia senhor")

    def test_falha_do_modelo_retorna_vazio(self):
        def explodir(*args, **kwargs):
            raise RuntimeError("falhou")

        modelo = types.SimpleNamespace(transcribe=explodir)
        pedaco = np.array([1000, -1000], dtype=np.int16)
        self.assertEqual(a.transcrever_frase(modelo, [pedaco]), "")

    def test_ruido_abaixo_do_piso_nao_chama_whisper(self):
        chamadas = []

        def transcrever(*args, **kwargs):
            chamadas.append(1)
            return [], None

        modelo = types.SimpleNamespace(transcribe=transcrever)
        pedaco = np.array([10, -10] * 8, dtype=np.int16)
        self.assertEqual(a.transcrever_frase(modelo, [pedaco]), "")
        self.assertEqual(chamadas, [])


class Microfone(unittest.TestCase):
    def test_sem_ffmpeg_retorna_none(self):
        self.assertIsNone(a.encontrar_microfone_hud(None))

    def test_prefere_microfone_realtek(self):
        saida = (
            '[dshow @ 1] "Alto-falantes (Realtek(R) Audio)" (audio)\n'
            '[dshow @ 1] "Grupo de Microfones (Realtek(R) Audio)" (audio)\n'
        )
        concluido = types.SimpleNamespace(stderr=saida, stdout="")
        with patch("jarvis.audio.subprocess.run", return_value=concluido):
            escolhido = a.encontrar_microfone_hud("ffmpeg")
        self.assertIn("Microfones", escolhido)

    def test_apenas_saida_retorna_none(self):
        saida = '[dshow @ 1] "Alto-falantes (Realtek(R) Audio)" (audio)\n'
        concluido = types.SimpleNamespace(stderr=saida, stdout="")
        with patch("jarvis.audio.subprocess.run", return_value=concluido):
            self.assertIsNone(a.encontrar_microfone_hud("ffmpeg"))

    def test_ffmpeg_falha_retorna_none(self):
        with patch("jarvis.audio.subprocess.run", side_effect=OSError("sem ffmpeg")):
            self.assertIsNone(a.encontrar_microfone_hud("ffmpeg"))

    def test_variavel_jarvis_mic_forca_dispositivo(self):
        saida = (
            '[dshow @ 1] "Grupo de Microfones (Realtek(R) Audio)" (audio)\n'
            '[dshow @ 1] "Microfone USB" (audio)\n'
        )
        concluido = types.SimpleNamespace(stderr=saida, stdout="")
        with patch("jarvis.audio.subprocess.run", return_value=concluido), patch.dict(
            os.environ, {"JARVIS_MIC": "USB"}
        ):
            escolhido = a.encontrar_microfone_hud("ffmpeg")
        self.assertEqual(escolhido, "Microfone USB")

    def test_escolha_forcada_inexistente_cai_no_automatico(self):
        saida = '[dshow @ 1] "Grupo de Microfones (Realtek(R) Audio)" (audio)\n'
        concluido = types.SimpleNamespace(stderr=saida, stdout="")
        with patch("jarvis.audio.subprocess.run", return_value=concluido):
            escolhido = a.encontrar_microfone_hud("ffmpeg", preferido="Inexistente")
        self.assertIn("Microfones", escolhido)


class FfmpegNoSistema(unittest.TestCase):
    def test_usa_o_path_quando_existe(self):
        with patch("jarvis.audio.shutil.which", return_value=r"C:\ffmpeg.exe"):
            self.assertEqual(a.encontrar_ffmpeg_hud(), r"C:\ffmpeg.exe")

    def test_procura_no_winget(self):
        with patch("jarvis.audio.shutil.which", return_value=None), patch(
            "jarvis.audio.os.walk",
            return_value=[("C:\\WinGet\\ffmpeg", [], ["ffmpeg.exe"])],
        ):
            caminho = a.encontrar_ffmpeg_hud()
        self.assertTrue(caminho.endswith("ffmpeg.exe"))

    def test_ausente_retorna_none(self):
        with patch("jarvis.audio.shutil.which", return_value=None), patch(
            "jarvis.audio.os.walk", return_value=[]
        ):
            self.assertIsNone(a.encontrar_ffmpeg_hud())


class TtsEmMemoria(unittest.TestCase):
    def tearDown(self):
        a.tts_encerrando[0] = False
        with a.trava_tts:
            a.tts_estados.clear()

    def test_gerar_mp3_junta_partes_de_audio(self):
        class FakeCommunicate:
            def __init__(self, *args, **kwargs):
                pass

            async def stream(self):
                yield {"type": "audio", "data": b"abc"}
                yield {"type": "WordBoundary"}
                yield {"type": "audio", "data": b"def"}

        with patch("jarvis.audio.edge_tts.Communicate", FakeCommunicate):
            self.assertEqual(a.gerar_mp3_memoria("Ola"), b"abcdef")

    def test_agendar_cria_estado_e_url(self):
        url = a.agendar_tts("Ola, senhor")
        self.assertTrue(url.startswith("/api/tts/"))
        chave = url.rsplit("/", 1)[1]
        self.assertIn(chave, a.tts_estados)

    def test_agendar_mantem_cache_limpo(self):
        for _ in range(30):
            a.agendar_tts("frase")
        self.assertLessEqual(len(a.tts_estados), 24)

    def test_worker_entrega_mp3(self):
        a.tts_encerrando[0] = False
        original = a.gerar_mp3_memoria
        a.gerar_mp3_memoria = lambda texto: b"mp3"
        try:
            thread = threading.Thread(target=a.worker_tts, daemon=True)
            thread.start()
            url = a.agendar_tts("Ola")
            chave = url.rsplit("/", 1)[1]
            registrado = a.tts_estados[chave]
            self.assertTrue(registrado["pronto"].wait(2))
            self.assertEqual(registrado["dados"], b"mp3")
            a.fila_tts.put(None)
            a.fila_tts.join()
            thread.join(2)
        finally:
            a.gerar_mp3_memoria = original

    def test_worker_marca_falha_como_vazio(self):
        a.tts_encerrando[0] = False
        original = a.gerar_mp3_memoria
        a.gerar_mp3_memoria = lambda texto: (_ for _ in ()).throw(RuntimeError("sem rede"))
        try:
            thread = threading.Thread(target=a.worker_tts, daemon=True)
            thread.start()
            url = a.agendar_tts("Ola")
            chave = url.rsplit("/", 1)[1]
            registrado = a.tts_estados[chave]
            self.assertTrue(registrado["pronto"].wait(2))
            self.assertEqual(registrado["dados"], b"")
            a.fila_tts.put(None)
            a.fila_tts.join()
            thread.join(2)
        finally:
            a.gerar_mp3_memoria = original


class AudioEmDisco(unittest.TestCase):
    def test_gerar_audio_grava_e_limpa_antigos(self):
        pasta = tempfile.mkdtemp()
        antigos = []
        for indice in range(10):
            caminho = os.path.join(pasta, f"resposta_{indice}.mp3")
            with open(caminho, "wb") as arquivo:
                arquivo.write(b"x")
            os.utime(caminho, (1000 + indice, 1000 + indice))
            antigos.append(caminho)

        class FakeCommunicate:
            def __init__(self, *args, **kwargs):
                pass

            async def save(self, caminho):
                with open(caminho, "wb") as arquivo:
                    arquivo.write(b"novo")

        with patch("jarvis.audio.PASTA_AUDIO", pasta), patch(
            "jarvis.audio.edge_tts.Communicate", FakeCommunicate
        ):
            nome = a.gerar_audio("Ola, senhor")

        self.assertTrue(nome.startswith("resposta_"))
        self.assertTrue(os.path.exists(os.path.join(pasta, nome)))
        restantes = [f for f in os.listdir(pasta) if f.endswith(".mp3")]
        self.assertLessEqual(len(restantes), 9)

        for arquivo in os.listdir(pasta):
            os.unlink(os.path.join(pasta, arquivo))
        os.rmdir(pasta)

    def test_falar_local_sem_dll_retorna_none(self):
        with patch("jarvis.audio.os.path.exists", return_value=False):
            self.assertIsNone(a.falar_local("Ola"))

    def test_falar_local_com_falha_retorna_none(self):
        import builtins

        original = builtins.__import__

        def importar(nome, *args, **kwargs):
            if nome == "clr":
                raise ImportError("pythonnet ausente")
            return original(nome, *args, **kwargs)

        with patch("jarvis.audio.os.path.exists", return_value=True), patch(
            "builtins.__import__", side_effect=importar
        ):
            self.assertIsNone(a.falar_local("Ola"))


if __name__ == "__main__":
    unittest.main()
