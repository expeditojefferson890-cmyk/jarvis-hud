"""Testes do cerebro: prompts, eventos, reserva e rodizio da Groq, sem rede."""

import json
import os
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import cerebro as c  # noqa: E402


class InstrucoesEPrompt(unittest.TestCase):
    def test_carrega_o_agents_md(self):
        texto = c.carregar_instrucoes()
        self.assertIn("J.A.R.V.I.S.", texto)

    def test_fallback_quando_agents_ausente(self):
        with patch("builtins.open", side_effect=OSError("ausente")):
            texto = c.carregar_instrucoes()
        self.assertIn("portugues", texto)

    def test_prompt_sistema_avisa_sobre_conteudo_nao_confiavel(self):
        c._prompt_sistema = None
        primeiro = c.prompt_sistema()
        self.assertIn("não confiável", primeiro)
        self.assertIs(primeiro, c.prompt_sistema())

    def test_modelos_gemini(self):
        self.assertEqual(c.modelos_gemini(), ["gemini-3.5-flash-lite"])


class Eventos(unittest.TestCase):
    def setUp(self):
        c.tempos_etapas.clear()

    def tearDown(self):
        c.tempos_etapas.clear()

    def test_evento_frase_json(self):
        with patch("jarvis.cerebro.agendar_tts", return_value="/api/tts/abc"):
            linha = c.evento_frase_json("Olá, senhor.")
        dados = json.loads(linha)
        self.assertEqual(dados["tipo"], "frase")
        self.assertEqual(dados["texto"], "Olá, senhor.")
        self.assertEqual(dados["audio"], "/api/tts/abc")

    def test_evento_fim_json(self):
        dados = json.loads(c.evento_fim_json("resposta final"))
        self.assertEqual(dados, {"tipo": "fim", "resposta": "resposta final"})

    def test_evento_fim_com_timer(self):
        c.tempos_etapas.update({"Gravacao": 1.0, "_ia_inicio": 0.0, "IA": 0.0})
        with patch("jarvis.cerebro.time.time", return_value=2.5):
            linha = c.evento_fim_json("pronto")
        self.assertEqual(json.loads(linha)["tipo"], "fim")


class DictChamada(unittest.TestCase):
    def test_usa_model_dump_quando_disponivel(self):
        chamada = types.SimpleNamespace(model_dump=lambda: {"id": "x"})
        self.assertEqual(c._dict_chamada(chamada), {"id": "x"})

    def test_fallback_manual(self):
        funcao = types.SimpleNamespace(name="noticias", arguments="{}")
        chamada = types.SimpleNamespace(id="call_1", function=funcao)
        chamada.model_dump = lambda: (_ for _ in ()).throw(AttributeError("sem dump"))
        dados = c._dict_chamada(chamada)
        self.assertEqual(dados["function"]["name"], "noticias")
        self.assertEqual(dados["id"], "call_1")


class Reserva(unittest.TestCase):
    def _resposta(self, conteudo):
        class Resposta:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps(
                    {"choices": [{"message": {"content": conteudo}}]}
                ).encode("utf-8")

        return Resposta()

    def test_sem_chave_orienta_variavel(self):
        with patch.dict(os.environ, {}, clear=True):
            resposta = c.chamar_reserva("oi", "motivo")
        self.assertIn("OPENROUTER_API_KEY", resposta)

    def test_resposta_da_reserva(self):
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "x"}), patch(
            "jarvis.cerebro.urllib.request.urlopen",
            return_value=self._resposta("  pronto  "),
        ) as urlopen:
            self.assertEqual(c.chamar_reserva("oi", "motivo"), "pronto")
        pedido = urlopen.call_args[0][0]
        self.assertEqual(pedido.get_header("Authorization"), "Bearer x")

    def test_resposta_vazia_avisa(self):
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "x"}), patch(
            "jarvis.cerebro.urllib.request.urlopen",
            return_value=self._resposta(""),
        ):
            self.assertIn("Sem resposta", c.chamar_reserva("oi", "motivo"))

    def test_cota_esgotada(self):
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "x"}), patch(
            "jarvis.cerebro.urllib.request.urlopen",
            side_effect=RuntimeError("429 rate limit"),
        ):
            self.assertIn("cota", c.chamar_reserva("oi", "motivo"))

    def test_falha_generica(self):
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "x"}), patch(
            "jarvis.cerebro.urllib.request.urlopen", side_effect=OSError("sem rede")
        ):
            self.assertIn("reserva falharam", c.chamar_reserva("oi", "motivo"))


class RodizioRapido(unittest.TestCase):
    def _resposta_json(self, conteudo):
        class Resposta:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps(
                    {"choices": [{"message": {"content": conteudo}}]}
                ).encode("utf-8")

        return Resposta()

    def test_sem_chave_usa_reserva(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}):
            with patch("jarvis.cerebro.chamar_reserva", return_value="reserva") as reserva:
                self.assertEqual(c.chamar_rapido("oi"), "reserva")
        reserva.assert_called_once()

    def test_resposta_da_groq(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": "x"}), patch(
            "jarvis.cerebro.urllib.request.urlopen", return_value=self._resposta_json("ola")
        ), patch("jarvis.cerebro.registrar_historico") as registrar:
            self.assertEqual(c.chamar_rapido("oi"), "ola")
        registrar.assert_called_once_with("oi", "ola")

    def test_troca_de_modelo_quando_um_falha(self):
        chamadas = []

        def urlopen(pedido, timeout=0):
            chamadas.append(pedido.full_url)
            if len(chamadas) == 1:
                raise OSError("modelo ocupado")
            return self._resposta_json("segundo modelo")

        with patch.dict(os.environ, {"GROQ_API_KEY": "x"}), patch(
            "jarvis.cerebro.urllib.request.urlopen", side_effect=urlopen
        ), patch("jarvis.cerebro.registrar_historico"):
            self.assertEqual(c.chamar_rapido("oi"), "segundo modelo")
        self.assertEqual(len(chamadas), 2)

    def test_todos_falham_cai_na_reserva(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": "x"}), patch(
            "jarvis.cerebro.urllib.request.urlopen", side_effect=OSError("sem rede")
        ), patch("jarvis.cerebro.chamar_reserva", return_value="reserva final"):
            self.assertEqual(c.chamar_rapido("oi"), "reserva final")


class GroqSDK(unittest.TestCase):
    def test_sem_chave_lanca_erro(self):
        with patch.object(c, "CHAVE_GROQ", ""):
            with self.assertRaises(RuntimeError):
                list(c.gerar_groq([], "oi"))

    def test_fluxo_com_ferramenta_e_resposta_final(self):
        class Mensagem:
            def __init__(self, conteudo=None, chamadas=None):
                self.content = conteudo
                self.tool_calls = chamadas

        class Resposta:
            def __init__(self, mensagem):
                self.choices = [types.SimpleNamespace(message=mensagem)]

        chamada = types.SimpleNamespace(
            id="call_1",
            function=types.SimpleNamespace(name="noticias", arguments="{}"),
            model_dump=lambda: {
                "id": "call_1",
                "type": "function",
                "function": {"name": "noticias", "arguments": "{}"},
            },
        )
        respostas = [
            Resposta(Mensagem(chamadas=[chamada])),
            Resposta(Mensagem(conteudo="Pronto, senhor.")),
        ]

        class FakeGroq:
            def __init__(self, api_key=None):
                self.chat = types.SimpleNamespace(
                    completions=types.SimpleNamespace(create=lambda **kwargs: respostas.pop(0))
                )

        falso_modulo = types.SimpleNamespace(Groq=FakeGroq)
        with patch.object(c, "CHAVE_GROQ", "x"), patch.dict(sys.modules, {"groq": falso_modulo}), patch(
            "jarvis.cerebro.executar_ferramenta", return_value="notícias"
        ) as executar, patch("jarvis.cerebro.agendar_tts", return_value="/api/tts/x"), patch(
            "jarvis.cerebro.registrar_historico"
        ):
            linhas = list(c.gerar_groq([], "quais as notícias"))
        self.assertEqual(len(linhas), 2)
        self.assertEqual(json.loads(linhas[0])["tipo"], "frase")
        self.assertEqual(json.loads(linhas[1])["tipo"], "fim")
        executar.assert_called_once_with("noticias", {})


class ClienteGemini(unittest.TestCase):
    def test_sem_chave_nao_cria_cliente(self):
        with patch.object(c, "_cliente_gemini", None), patch.object(c, "CHAVE_GEMINI", ""):
            c.iniciar_cliente_gemini()
            self.assertIsNone(c._cliente_gemini)

    def test_cliente_existente_e_reutilizado(self):
        cliente = object()
        with patch.object(c, "_cliente_gemini", cliente), patch.object(
            c, "iniciar_cliente_gemini"
        ) as iniciar:
            self.assertIs(c.cliente_gemini(), cliente)
        iniciar.assert_not_called()

    def test_cria_cliente_com_a_chave(self):
        falso = types.ModuleType("google.genai")
        falso.Client = lambda api_key: "cliente"
        google = types.ModuleType("google")
        google.genai = falso
        c._cliente_gemini = None
        try:
            with patch.object(c, "CHAVE_GEMINI", "chave"), patch.dict(
                sys.modules, {"google": google, "google.genai": falso}
            ):
                c.iniciar_cliente_gemini()
            self.assertEqual(c._cliente_gemini, "cliente")
        finally:
            c._cliente_gemini = None


if __name__ == "__main__":
    unittest.main()
