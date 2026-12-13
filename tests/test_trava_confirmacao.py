"""Trava de dupla confirmacao (jarvis.ferramentas) e token local (jarvis.servidor).

Roda com: python -m unittest discover -s tests -v
"""

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import ferramentas as h  # noqa: E402
from jarvis import servidor as s  # noqa: E402


class TravaDeConfirmacao(unittest.TestCase):
    def setUp(self):
        self.executados = []
        h._executar_pendente = lambda nome, args: (
            self.executados.append((nome, args)),
            "EXECUTADO " + nome,
        )[1]
        h.chamar_opencode = lambda pedido: (
            self.executados.append(("opencode", pedido)),
            "saida do opencode",
        )[1]
        self._limpar()

    def tearDown(self):
        self._limpar()

    def _limpar(self):
        h.acao_pendente.update(
            nome=None, argumentos=None, descricao=None, expira=0.0, confirmacoes=0
        )

    def test_excluir_email_arma_sem_executar(self):
        mensagem = h.executar_ferramenta("excluir_email", {"id_email": 5})
        self.assertIn("CONFIRMACAO_NECESSARIA", mensagem)
        self.assertEqual(h.acao_pendente["nome"], "excluir_email")
        self.assertEqual(h.acao_pendente["confirmacoes"], 0)
        self.assertEqual(self.executados, [])

    def test_uma_confirmacao_nao_executa(self):
        h.executar_ferramenta("excluir_email", {"id_email": 5})
        tratado, resposta = h.avancar_confirmacao("confirmar")
        self.assertTrue(tratado)
        self.assertIn("Primeira", resposta)
        self.assertEqual(self.executados, [])
        self.assertEqual(h.acao_pendente["confirmacoes"], 1)

    def test_duas_confirmacoes_executam(self):
        h.executar_ferramenta("excluir_email", {"id_email": 5})
        h.avancar_confirmacao("confirmar")
        tratado, resposta = h.avancar_confirmacao("confirmar")
        self.assertTrue(tratado)
        self.assertIn("EXECUTADO", resposta)
        self.assertEqual([x[0] for x in self.executados], ["excluir_email"])
        self.assertIsNone(h.acao_pendente["nome"])

    def test_cancelar_descarta(self):
        h.executar_ferramenta("excluir_email", {"id_email": 5})
        tratado, resposta = h.avancar_confirmacao("nao, cancela")
        self.assertTrue(tratado)
        self.assertIn("cancelada", resposta.lower())
        self.assertIsNone(h.acao_pendente["nome"])
        self.assertEqual(self.executados, [])

    def test_expiracao_ignora_confirmacao(self):
        h.registrar_pendencia("excluir_email", {"id_email": 5}, "excluir o e-mail 5")
        h.acao_pendente["expira"] = time.time() - 1
        tratado, _ = h.avancar_confirmacao("confirmar")
        self.assertFalse(tratado)
        self.assertEqual(self.executados, [])
        self.assertIsNone(h.acao_pendente["nome"])

    def test_sem_pendencia_nao_faz_nada(self):
        tratado, resposta = h.avancar_confirmacao("confirmar")
        self.assertFalse(tratado)
        self.assertEqual(resposta, "")

    def test_variacoes_de_confirmacao(self):
        confirmam = ["confirmar", "confirmo", "sim, pode fazer", "pode", "tenho certeza", "claro"]
        for frase in confirmam:
            self.assertEqual(h.classificar_confirmacao(frase), "confirmar", frase)

    def test_frase_mista_nao_confirma(self):
        for frase in ["sim, e abra o navegador", "apague tudo agora", "nao sei", ""]:
            self.assertEqual(h.classificar_confirmacao(frase), "", frase)

    def test_delegar_destrutivo_arma_pendencia(self):
        mensagem = h.executar_ferramenta(
            "delegar_ao_opencode", {"pedido": "apague a pasta Downloads/teste"}
        )
        self.assertIn("CONFIRMACAO_NECESSARIA", mensagem)
        self.assertEqual(self.executados, [])
        h.avancar_confirmacao("confirmar")
        h.avancar_confirmacao("confirmar")
        self.assertEqual([x[0] for x in self.executados], ["delegar_ao_opencode"])

    def test_delegar_leitura_executa_direto(self):
        h.executar_ferramenta("delegar_ao_opencode", {"pedido": "liste os arquivos"})
        self.assertIsNone(h.acao_pendente["nome"])
        self.assertEqual([x[0] for x in self.executados], ["opencode"])

    def test_verbos_destrutivos_reconhecidos(self):
        for pedido in [
            "apague a pasta",
            "delete o arquivo",
            "mova os downloads",
            "limpe a area de trabalho",
            "sobrescreva o AGENTS.md",
            "envie um email",
        ]:
            self.assertTrue(h.precisa_confirmacao(pedido), pedido)

    def test_pedido_inocente_passa(self):
        for pedido in ["liste os arquivos", "leia o AGENTS.md", "quais sao as noticias"]:
            self.assertFalse(h.precisa_confirmacao(pedido), pedido)


class TokenLocal(unittest.TestCase):
    """O servidor so aceita escrita com o token entregue na pagina."""

    def setUp(self):
        self.cliente = s.app.test_client()

    def test_post_sem_token_recebe_403(self):
        resposta = self.cliente.post("/api/status", json={"status": "STANDBY"})
        self.assertEqual(resposta.status_code, 403)

    def test_post_com_token_passa(self):
        resposta = self.cliente.post(
            "/api/status",
            json={"status": "STANDBY"},
            headers={"X-Jarvis-Token": s.TOKEN_HUD},
        )
        self.assertEqual(resposta.status_code, 200)

    def test_pagina_entrega_o_token(self):
        corpo = self.cliente.get("/").get_data(as_text=True)
        self.assertIn(s.TOKEN_HUD, corpo)
        self.assertNotIn("__TOKEN__", corpo)


if __name__ == "__main__":
    unittest.main()
