"""Testes das rotas da HUD: token, telemetria, saude, clima, audio, comando e chat."""

import json
import os
import sys
import threading
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import servidor as s  # noqa: E402

TOKEN = {"X-Jarvis-Token": s.TOKEN_HUD}


def _json(resposta):
    return json.loads(resposta.data.decode("utf-8"))


class BaseRotas(unittest.TestCase):
    def setUp(self):
        s.app.testing = True
        self.cliente = s.app.test_client()
        self.estado_original = dict(s.estado)
        with s.trava_estado:
            s.estado.update(status="STANDBY", ultimo_usuario="", ultima_resposta="")
        self._limpar_fila()
        s._clima_cache.update(dados=None, atualizado=0.0)
        s.tempos_etapas.clear()

    def tearDown(self):
        with s.trava_estado:
            s.estado.clear()
            s.estado.update(self.estado_original)
        self._limpar_fila()
        s._clima_cache.update(dados=None, atualizado=0.0)
        s.tempos_etapas.clear()
        with s.trava_tts:
            s.tts_estados.clear()

    def _limpar_fila(self):
        while True:
            try:
                s.fila_comandos_ui.get_nowait()
            except Exception:
                break

    def postar(self, rota, dados=None):
        return self.cliente.post(rota, json=dados or {}, headers=TOKEN)


class PaginaEToken(BaseRotas):
    def test_index_embute_o_token(self):
        resposta = self.cliente.get("/")
        self.assertEqual(resposta.status_code, 200)
        corpo = resposta.data.decode("utf-8")
        self.assertIn(s.TOKEN_HUD, corpo)
        self.assertNotIn("__TOKEN__", corpo)

    def test_escrita_sem_token_e_recusada(self):
        resposta = self.cliente.post("/api/status", json={"status": "TESTE"})
        self.assertEqual(resposta.status_code, 403)
        self.assertIn("Token", _json(resposta)["erro"])

    def test_escrita_com_token_e_aceita(self):
        resposta = self.postar("/api/status", {"status": "falando"})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(s.estado["status"], "FALANDO")

    def test_status_e_truncado(self):
        self.postar("/api/status", {"status": "a" * 60})
        self.assertEqual(len(s.estado["status"]), 20)


class TelemetriaESaude(BaseRotas):
    def test_telemetria_traz_metricas(self):
        resumo = {"ok": True, "versao": "1.0.0", "falhas": []}
        with patch("jarvis.servidor.saude_mod.resumo", return_value=resumo), patch.dict(
            s.mic_diagnostico,
            {"nivel": 12.34, "ativo": True, "dispositivo": "Mic", "ultimo_sinal": 0.0},
        ):
            resposta = self.cliente.get("/api/telemetria")
        self.assertEqual(resposta.status_code, 200)
        dados = _json(resposta)
        self.assertEqual(dados["versao"], "1.0.0")
        self.assertEqual(dados["saude"], resumo)
        self.assertIn("cpu", dados)
        self.assertIn("ram", dados)
        self.assertIn("disco", dados)
        self.assertEqual(dados["mic_dispositivo"], "Mic")

    def test_api_saude(self):
        with patch("jarvis.servidor.saude_mod.resumo", return_value={"ok": True}) as resumo:
            resposta = self.cliente.get("/api/saude")
        self.assertEqual(_json(resposta), {"ok": True})
        resumo.assert_called_once_with(forcar=True)


class Clima(BaseRotas):
    def test_usa_cache_quando_recente(self):
        s._clima_cache.update(dados={"temperatura": "30"}, atualizado=9e9)
        with patch("jarvis.servidor.urllib.request.urlopen") as urlopen:
            resposta = self.cliente.get("/api/clima")
        self.assertEqual(_json(resposta), {"temperatura": "30"})
        urlopen.assert_not_called()

    def test_busca_e_guarda(self):
        class Resposta:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps(
                    {
                        "current_condition": [
                            {
                                "temp_C": "28",
                                "weatherDesc": [{"value": "Sol"}],
                                "windspeedKmph": "10",
                                "humidity": "40",
                            }
                        ]
                    }
                ).encode("utf-8")

        with patch("jarvis.servidor.urllib.request.urlopen", return_value=Resposta()):
            dados = _json(self.cliente.get("/api/clima"))
        self.assertEqual(dados["temperatura"], "28")
        self.assertEqual(dados["condicao"], "Sol")
        self.assertEqual(s._clima_cache["dados"], dados)

    def test_falha_de_rede_nao_quebra(self):
        with patch("jarvis.servidor.urllib.request.urlopen", side_effect=OSError("sem rede")):
            resposta = self.cliente.get("/api/clima")
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(_json(resposta), {})


class OuvidoEComandos(BaseRotas):
    def test_escuta_liga_modo_continuo(self):
        resposta = self.postar("/api/escuta", {"ativo": True, "continuo": True})
        self.assertEqual(_json(resposta)["continuo"], True)
        self.assertTrue(s.ouvido_ativo.is_set())
        self.assertTrue(s.modo_continuo.is_set())
        self.postar("/api/escuta", {"ativo": False, "continuo": False})
        self.assertFalse(s.ouvido_ativo.is_set())
        self.assertFalse(s.modo_continuo.is_set())

    def test_ouvido_ocupado_e_livre(self):
        self.postar("/api/ouvido_ocupado")
        self.assertTrue(s.ouvido_ocupado.is_set())
        self.postar("/api/ouvido_livre")
        self.assertFalse(s.ouvido_ocupado.is_set())

    def test_proximo_comando_vazio(self):
        self.assertEqual(_json(self.cliente.get("/api/proximo_comando")), {"texto": None})

    def test_proximo_comando_entrega_frase(self):
        s.fila_comandos_ui.put("abra a porta")
        self.assertEqual(
            _json(self.cliente.get("/api/proximo_comando")), {"texto": "abra a porta"}
        )


class AudioDaHud(BaseRotas):
    def test_tts_desconhecido_retorna_404(self):
        self.assertEqual(self.cliente.get("/api/tts/naoexiste").status_code, 404)

    def test_tts_pronto_entrega_mp3(self):
        evento = threading.Event()
        evento.set()
        s.tts_estados["abc"] = {"pronto": evento, "dados": b"mp3"}
        resposta = self.cliente.get("/api/tts/abc")
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.mimetype, "audio/mpeg")
        self.assertEqual(resposta.data, b"mp3")

    def test_tts_sem_dados_retorna_500(self):
        evento = threading.Event()
        evento.set()
        s.tts_estados["vazio"] = {"pronto": evento, "dados": b""}
        self.assertEqual(self.cliente.get("/api/tts/vazio").status_code, 500)

    def test_audio_inexistente_retorna_404(self):
        self.assertEqual(self.cliente.get("/audio/nao_existe.mp3").status_code, 404)


class ComandoRapido(BaseRotas):
    def test_comando_vazio(self):
        self.assertEqual(self.postar("/api/comando", {"texto": "  "}).status_code, 400)

    def test_confirmacao_pendente(self):
        with patch("jarvis.servidor.avancar_confirmacao", return_value=(True, "Confirmado, senhor.")), patch(
            "jarvis.servidor.registrar_historico"
        ), patch("jarvis.servidor.gerar_audio", return_value="conf.mp3"):
            dados = _json(self.postar("/api/comando", {"texto": "confirmar"}))
        self.assertEqual(dados["fonte"], "confirmacao")
        self.assertEqual(dados["audio"], "/audio/conf.mp3")

    def test_resposta_em_cache(self):
        texto = "pergunta repetida sobre o universo"
        chave = s.chave_pergunta(texto)
        s.cache_respostas[chave] = {"resposta": "42", "audio": "/audio/42.mp3"}
        try:
            with patch("jarvis.servidor.resposta_local", return_value=None):
                dados = _json(self.postar("/api/comando", {"texto": texto}))
        finally:
            s.cache_respostas.pop(chave, None)
        self.assertEqual(dados["fonte"], "cache")
        self.assertEqual(dados["resposta"], "42")
        self.assertEqual(dados["audio"], "/audio/42.mp3")

    def test_resposta_local_nao_vai_a_rede(self):
        with patch("jarvis.servidor.resposta_local", return_value="São 10 horas, senhor."), patch(
            "jarvis.servidor.registrar_historico"
        ), patch("jarvis.servidor.falar_local", return_value="local_x.wav"):
            dados = _json(self.postar("/api/comando", {"texto": "que horas são"}))
        self.assertEqual(dados["fonte"], "local")
        self.assertEqual(dados["audio"], "/audio/local_x.wav")
        self.assertEqual(s.estado["status"], "FALANDO")

    def test_acao_que_exige_confirmacao(self):
        with patch("jarvis.servidor.avancar_confirmacao", return_value=(False, "")), patch(
            "jarvis.servidor.resposta_local", return_value=None
        ), patch("jarvis.servidor.chave_pergunta", return_value="inexistente"), patch(
            "jarvis.servidor.eh_acao", return_value=True
        ), patch("jarvis.servidor.precisa_confirmacao", return_value=True), patch(
            "jarvis.servidor.registrar_pendencia", return_value="CONFIRMACAO_NECESSARIA: apagar"
        ), patch("jarvis.servidor.registrar_historico"), patch(
            "jarvis.servidor.gerar_audio", return_value="pend.mp3"
        ):
            dados = _json(self.postar("/api/comando", {"texto": "apague a pasta"}))
        self.assertEqual(dados["fonte"], "confirmacao")
        self.assertIn("CONFIRMACAO_NECESSARIA", dados["resposta"])
        self.assertEqual(dados["audio"], "/audio/pend.mp3")

    def test_acao_executada(self):
        with patch("jarvis.servidor.avancar_confirmacao", return_value=(False, "")), patch(
            "jarvis.servidor.resposta_local", return_value=None
        ), patch("jarvis.servidor.chave_pergunta", return_value="inexistente"), patch(
            "jarvis.servidor.eh_acao", return_value=True
        ), patch("jarvis.servidor.precisa_confirmacao", return_value=False), patch(
            "jarvis.servidor.executar_acao", return_value="**feito**"
        ), patch("jarvis.servidor.registrar_historico"), patch(
            "jarvis.servidor.gerar_audio", return_value="acao.mp3"
        ), patch("jarvis.servidor.guardar_cache") as guardar:
            dados = _json(self.postar("/api/comando", {"texto": "liste os arquivos"}))
        self.assertEqual(dados["fonte"], "acao")
        self.assertEqual(dados["resposta"], "feito")
        guardar.assert_called_once()

    def test_resposta_rapida(self):
        with patch("jarvis.servidor.avancar_confirmacao", return_value=(False, "")), patch(
            "jarvis.servidor.resposta_local", return_value=None
        ), patch("jarvis.servidor.chave_pergunta", return_value="inexistente"), patch(
            "jarvis.servidor.eh_acao", return_value=False
        ), patch("jarvis.servidor.chamar_rapido", return_value="resposta rápida"), patch(
            "jarvis.servidor.registrar_historico"
        ), patch("jarvis.servidor.gerar_audio", return_value="rapida.mp3"), patch(
            "jarvis.servidor.guardar_cache"
        ):
            dados = _json(self.postar("/api/comando", {"texto": "conte uma piada"}))
        self.assertEqual(dados["fonte"], "rapido")
        self.assertEqual(dados["audio"], "/audio/rapida.mp3")

    def test_falha_de_audio_e_reportada(self):
        with patch("jarvis.servidor.avancar_confirmacao", return_value=(False, "")), patch(
            "jarvis.servidor.resposta_local", return_value=None
        ), patch("jarvis.servidor.chave_pergunta", return_value="inexistente"), patch(
            "jarvis.servidor.eh_acao", return_value=False
        ), patch("jarvis.servidor.chamar_rapido", return_value="resposta"), patch(
            "jarvis.servidor.registrar_historico"
        ), patch("jarvis.servidor.gerar_audio", side_effect=RuntimeError("sem rede")), patch(
            "jarvis.servidor.definir_status"
        ) as definir:
            dados = _json(self.postar("/api/comando", {"texto": "conte uma piada"}))
        self.assertIsNone(dados["audio"])
        self.assertIn("Audio falhou", dados["erro"])
        definir.assert_called_once_with("STANDBY")


class ChatEmStreaming(BaseRotas):
    def test_chat_vazio(self):
        self.assertEqual(self.postar("/api/chat", {"texto": ""}).status_code, 400)

    def _linhas(self, resposta):
        return [
            json.loads(linha)
            for linha in resposta.data.decode("utf-8").splitlines()
            if linha.strip()
        ]

    def test_chat_local_responde_na_hora(self):
        with patch("jarvis.servidor.avancar_confirmacao", return_value=(False, "")), patch(
            "jarvis.servidor.resposta_local", return_value="Olá, senhor."
        ), patch("jarvis.servidor.agendar_tts", return_value="/api/tts/1"), patch(
            "jarvis.servidor.registrar_historico"
        ):
            resposta = self.postar("/api/chat", {"texto": "oi"})
        linhas = self._linhas(resposta)
        self.assertEqual(linhas[0]["tipo"], "frase")
        self.assertEqual(linhas[-1]["tipo"], "fim")

    def test_chat_usa_cache(self):
        texto = "pergunta cacheada do chat"
        chave = s.chave_pergunta(texto)
        s.cache_respostas[chave] = {"resposta": "do cache", "audio": None}
        try:
            with patch("jarvis.servidor.avancar_confirmacao", return_value=(False, "")), patch(
                "jarvis.servidor.resposta_local", return_value=None
            ), patch("jarvis.servidor.agendar_tts", return_value="/api/tts/2"), patch(
                "jarvis.servidor.registrar_historico"
            ):
                linhas = self._linhas(self.postar("/api/chat", {"texto": texto}))
        finally:
            s.cache_respostas.pop(chave, None)
        self.assertEqual(linhas[0]["texto"], "do cache")

    def test_chat_gemini_streaming(self):
        pedaco = types.SimpleNamespace(
            candidates=[
                types.SimpleNamespace(
                    content=types.SimpleNamespace(
                        parts=[types.SimpleNamespace(text="Olá, senhor.", function_call=None)]
                    )
                )
            ]
        )

        class Modelos:
            def generate_content_stream(self, **kwargs):
                return [pedaco]

        cliente = types.SimpleNamespace(models=Modelos())

        with patch("jarvis.servidor.avancar_confirmacao", return_value=(False, "")), patch(
            "jarvis.servidor.resposta_local", return_value=None
        ), patch("jarvis.servidor.chave_pergunta", return_value="inexistente"), patch(
            "jarvis.servidor.cliente_gemini", return_value=cliente
        ), patch("jarvis.servidor.eh_acao", return_value=False), patch(
            "jarvis.servidor.agendar_tts", return_value="/api/tts/3"
        ), patch("jarvis.servidor.registrar_historico"):
            linhas = self._linhas(self.postar("/api/chat", {"texto": "bom dia"}))

        self.assertEqual(linhas[0]["texto"], "Olá, senhor.")
        self.assertEqual(linhas[-1]["tipo"], "fim")
        self.assertEqual(linhas[-1]["resposta"], "Olá, senhor.")

    def test_chat_gemini_com_ferramenta(self):
        chamada = types.SimpleNamespace(name="noticias", args={})
        pedaco = types.SimpleNamespace(
            candidates=[
                types.SimpleNamespace(
                    content=types.SimpleNamespace(
                        parts=[types.SimpleNamespace(text="", function_call=chamada)]
                    )
                )
            ]
        )
        final = types.SimpleNamespace(text="Cinco destaques, senhor.")

        class Modelos:
            def generate_content_stream(self, **kwargs):
                return [pedaco]

            def generate_content(self, **kwargs):
                return final

        cliente = types.SimpleNamespace(models=Modelos())

        with patch("jarvis.servidor.avancar_confirmacao", return_value=(False, "")), patch(
            "jarvis.servidor.resposta_local", return_value=None
        ), patch("jarvis.servidor.chave_pergunta", return_value="inexistente"), patch(
            "jarvis.servidor.cliente_gemini", return_value=cliente
        ), patch("jarvis.servidor.eh_acao", return_value=True), patch(
            "jarvis.servidor.ferramentas_gemini", return_value=[]
        ), patch("jarvis.servidor.executar_ferramenta", return_value="manchetes") as executar, patch(
            "jarvis.servidor.agendar_tts", return_value="/api/tts/4"
        ), patch("jarvis.servidor.registrar_historico"):
            linhas = self._linhas(self.postar("/api/chat", {"texto": "notícias"}))

        executar.assert_called_once_with("noticias", {})
        self.assertIn("Cinco destaques", linhas[-1]["resposta"])

    def test_chat_cai_na_reserva_quando_gemini_falha(self):
        with patch("jarvis.servidor.avancar_confirmacao", return_value=(False, "")), patch(
            "jarvis.servidor.resposta_local", return_value=None
        ), patch("jarvis.servidor.chave_pergunta", return_value="inexistente"), patch(
            "jarvis.servidor.cliente_gemini", return_value=None
        ), patch("jarvis.servidor.eh_acao", return_value=False), patch(
            "jarvis.servidor.chamar_rapido", return_value="reserva funcionando"
        ), patch("jarvis.servidor.agendar_tts", return_value="/api/tts/5"), patch(
            "jarvis.servidor.registrar_historico"
        ):
            linhas = self._linhas(self.postar("/api/chat", {"texto": "bom dia"}))
        self.assertEqual(linhas[-1]["resposta"], "reserva funcionando")


if __name__ == "__main__":
    unittest.main()
