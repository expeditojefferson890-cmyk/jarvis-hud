"""Testes do modo demonstração: sem credenciais, sem rede e sem microfone."""

import json
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import demo as d  # noqa: E402
from jarvis import saude  # noqa: E402
from jarvis import servidor as s  # noqa: E402


class Respostas(unittest.TestCase):
    def setUp(self):
        d.ativar()

    def tearDown(self):
        d.desativar()

    def test_ativar_e_desativar(self):
        self.assertTrue(d.ativo)
        d.desativar()
        self.assertFalse(d.ativo)

    def test_assuntos_reconhecidos(self):
        casos = {
            "leia meus e-mails": "caixa de entrada",
            "quais as notícias": "Manchetes simuladas",
            "como está o clima": "Clima simulado",
            "status do sistema": "Sistemas nominais",
            "conte uma piada": "programador",
            "quem é você": "J.A.R.V.I.S.",
            "obrigado": "disposição",
            "tchau": "Até logo",
        }
        for pergunta, esperado in casos.items():
            self.assertIn(esperado, d.resposta(pergunta), pergunta)

    def test_pergunta_desconhecida_avisa_que_e_simulacao(self):
        resposta = d.resposta("qual a capital da Mongólia")
        self.assertIn("simulada", resposta)
        self.assertIn("Nenhuma credencial", resposta)

    def test_emails_ficticios_respeitam_limite(self):
        self.assertEqual(len(d.emails(2)), 2)
        self.assertEqual(d.emails(0), [])
        self.assertEqual(len(d.emails(99)), 3)

    def test_noticias_ficticias_avisam(self):
        self.assertIn("simuladas", d.noticias().lower())


class Argumentos(unittest.TestCase):
    def tearDown(self):
        d.desativar()

    def test_flag_demo_ativa(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertTrue(d.configurar_por_argumentos(["--demo"]))

    def test_variavel_de_ambiente_ativa(self):
        with patch.dict(os.environ, {"JARVIS_DEMO": "1"}):
            self.assertTrue(d.configurar_por_argumentos([]))

    def test_sem_flag_nao_ativa(self):
        d.desativar()
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(d.configurar_por_argumentos([]))


class SaudeDemo(unittest.TestCase):
    def setUp(self):
        d.ativar()

    def tearDown(self):
        d.desativar()

    def test_resumo_marca_demo_e_nao_acusa_falhas(self):
        dados = saude.resumo(forcar=True)
        self.assertTrue(dados["ok"])
        self.assertTrue(dados["demo"])
        self.assertEqual(dados["falhas"], [])
        self.assertEqual(dados["microfone"]["dispositivo"], "demonstração")
        self.assertNotIn("chave", " ".join(dados["falhas"]).lower())


class RotasDemo(unittest.TestCase):
    def setUp(self):
        d.ativar()
        self.cliente = s.app.test_client()
        self.cabecalhos = {"X-Jarvis-Token": s.TOKEN_HUD}
        s.ouvido_ativo.clear()
        s.modo_continuo.clear()

    def tearDown(self):
        d.desativar()

    def test_chat_responde_em_streaming_sem_audio(self):
        resposta = self.cliente.post(
            "/api/chat",
            json={"texto": "quem é você"},
            headers=self.cabecalhos,
        )
        self.assertEqual(resposta.status_code, 200)
        eventos = [
            json.loads(linha)
            for linha in resposta.data.decode("utf-8").splitlines()
            if linha.strip()
        ]
        self.assertEqual([evento["tipo"] for evento in eventos], ["frase", "fim"])
        self.assertIsNone(eventos[0]["audio"])
        self.assertEqual(eventos[1]["fonte"], "demonstração")
        self.assertIn("J.A.R.V.I.S.", eventos[1]["resposta"])

    def test_comando_nao_gera_audio(self):
        resposta = self.cliente.post(
            "/api/comando",
            json={"texto": "status do sistema"},
            headers=self.cabecalhos,
        )
        dados = resposta.get_json()
        self.assertTrue(dados["demo"])
        self.assertIsNone(dados["audio"])
        self.assertEqual(dados["fonte"], "demonstração")

    def test_comando_vazio_e_rejeitado(self):
        resposta = self.cliente.post(
            "/api/comando", json={"texto": "  "}, headers=self.cabecalhos
        )
        self.assertEqual(resposta.status_code, 400)

    def test_telemetria_avisa_demo(self):
        dados = self.cliente.get("/api/telemetria").get_json()
        self.assertTrue(dados["demo"])
        self.assertEqual(dados["mic_dispositivo"], "demonstração")
        self.assertFalse(dados["mic_ativo"])
        self.assertEqual(dados["mic_nivel"], 0.0)
        self.assertIn("demo", dados["saude"])

    def test_telemetria_nao_mostra_ouvindo_sem_microfone(self):
        with s.trava_estado:
            s.estado["status"] = "OUVINDO"
        try:
            dados = self.cliente.get("/api/telemetria").get_json()
        finally:
            with s.trava_estado:
                s.estado["status"] = "STANDBY"
        self.assertEqual(dados["status"], "STANDBY")

    def test_saude_publica_esta_ok(self):
        dados = self.cliente.get("/api/saude").get_json()
        self.assertTrue(dados["ok"])
        self.assertTrue(dados["demo"])

    def test_clima_e_fixo_e_nao_vai_a_rede(self):
        with patch("jarvis.servidor.urllib.request.urlopen") as urlopen:
            dados = self.cliente.get("/api/clima").get_json()
        urlopen.assert_not_called()
        self.assertEqual(dados["temperatura"], "28")
        self.assertEqual(dados["condicao"], "Céu limpo")
        self.assertTrue(dados["demo"])

    def test_escuta_nao_liga_microfone(self):
        dados = self.cliente.post(
            "/api/escuta", json={"ativo": True, "continuo": True}, headers=self.cabecalhos
        ).get_json()
        self.assertTrue(dados["demo"])
        self.assertFalse(dados["ativo"])
        self.assertFalse(dados["continuo"])
        self.assertFalse(s.ouvido_ativo.is_set())

    def test_pagina_recebe_token_e_nao_fica_com_placeholder(self):
        html = self.cliente.get("/").get_data(as_text=True)
        self.assertIn(s.TOKEN_HUD, html)
        self.assertNotIn("__TOKEN__", html)


class MainDemo(unittest.TestCase):
    def tearDown(self):
        d.desativar()

    def test_main_demo_nao_liga_gemini_nem_microfone(self):
        d.desativar()
        with patch.object(d, "configurar_por_argumentos") as configurar, patch.object(
            s, "prompt_sistema"
        ) as prompt, patch.object(s, "iniciar_cliente_gemini") as gemini, patch.object(
            s, "iniciar_ouvido"
        ) as ouvido, patch.object(
            s.webview, "create_window", return_value=object()
        ), patch.object(s.webview, "start"), patch.object(
            s.estado_mod, "definir_janela"
        ):
            configurar.side_effect = lambda: d.ativar()
            s.main()
        self.assertTrue(d.ativo)
        prompt.assert_not_called()
        gemini.assert_not_called()
        ouvido.assert_not_called()


if __name__ == "__main__":
    unittest.main()
