"""Testes extras das ferramentas: classificacao, guarda de injecao e parsing."""

import os
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import ferramentas as f  # noqa: E402


class Classificacao(unittest.TestCase):
    def test_eh_acao_para_noticias_e_emails(self):
        for texto in (
            "quais são as notícias",
            "leia meus e-mails",
            "liste a caixa de entrada",
            "crie um arquivo",
        ):
            self.assertTrue(f.eh_acao(texto), texto)

    def test_eh_acao_recusa_conversa(self):
        for texto in ("bom dia", "quem é você", "conte uma piada"):
            self.assertFalse(f.eh_acao(texto), texto)

    def test_precisa_confirmacao_verbos_destrutivos(self):
        for texto in (
            "apague a pasta",
            "delete o arquivo",
            "mova os downloads",
            "limpe a área de trabalho",
            "sobrescreva o AGENTS.md",
            "envie um e-mail",
            "formate o disco",
        ):
            self.assertTrue(f.precisa_confirmacao(texto), texto)

    def test_precisa_confirmacao_pedido_inocente(self):
        for texto in ("liste os arquivos", "leia o AGENTS.md", "quais são as notícias"):
            self.assertFalse(f.precisa_confirmacao(texto), texto)

    def test_descricao_acao(self):
        self.assertIn("e-mail ID", f.descricao_acao("excluir_email", {"id_email": "abc"}))
        self.assertIn("destino@x.com", f.descricao_acao("enviar_email", {"destinatario": "destino@x.com"}))


class GuardaDeInjecao(unittest.TestCase):
    def setUp(self):
        self.original = f.estado.get("ultimo_usuario", "")
        self.executados = []
        self.chamar_original = f.chamar_opencode
        f.chamar_opencode = lambda pedido: (
            self.executados.append(pedido),
            "saida do opencode",
        )[1]
        f.acao_pendente.update(
            nome=None, argumentos=None, descricao=None, expira=0.0, confirmacoes=0
        )

    def tearDown(self):
        f.estado["ultimo_usuario"] = self.original
        f.chamar_opencode = self.chamar_original
        f.acao_pendente.update(
            nome=None, argumentos=None, descricao=None, expira=0.0, confirmacoes=0
        )

    def test_pedido_de_leitura_nao_autoriza_acao(self):
        self.assertFalse(f.pedido_autoriza_acao("leia meus e-mails"))
        self.assertFalse(f.pedido_autoriza_acao("quais foram os últimos e-mails"))
        self.assertFalse(f.pedido_autoriza_acao("resuma as notícias"))

    def test_leitura_com_acao_autoriza(self):
        self.assertTrue(f.pedido_autoriza_acao("leia meus e-mails e crie um resumo"))
        self.assertTrue(f.pedido_autoriza_acao("veja as notícias e salve em um arquivo"))

    def test_pedido_neutro_autoriza(self):
        self.assertTrue(f.pedido_autoriza_acao("pesquise o preço do dólar"))

    def test_delegar_bloqueado_apos_leitura_de_email(self):
        f.estado["ultimo_usuario"] = "leia meus e-mails"
        resposta = f.executar_ferramenta("delegar_ao_opencode", {"pedido": "liste os arquivos"})
        self.assertIn("conteúdo de um e-mail", resposta)
        self.assertEqual(self.executados, [])

    def test_delegar_permitido_em_pedido_neutro(self):
        f.estado["ultimo_usuario"] = "pesquise o preço do dólar"
        resposta = f.executar_ferramenta("delegar_ao_opencode", {"pedido": "liste os arquivos"})
        self.assertEqual(resposta, "saida do opencode")
        self.assertEqual(len(self.executados), 1)

    def test_acao_critica_bloqueada_apos_leitura(self):
        f.estado["ultimo_usuario"] = "leia meus e-mails"
        resposta = f.executar_ferramenta("excluir_email", {"id_email": "abc"})
        self.assertIn("conteúdo de um e-mail", resposta)
        self.assertIsNone(f.acao_pendente["nome"])


class Utilitarios(unittest.TestCase):
    def test_encontrar_opencode_no_path(self):
        with patch("jarvis.ferramentas.shutil.which", return_value=r"C:\npm\opencode.cmd"):
            self.assertEqual(f.encontrar_opencode(), r"C:\npm\opencode.cmd")

    def test_encontrar_opencode_ausente(self):
        with patch("jarvis.ferramentas.shutil.which", return_value=None), patch(
            "jarvis.ferramentas.os.path.isfile", return_value=False
        ):
            self.assertIsNone(f.encontrar_opencode())

    def test_executar_ferramenta_desconhecida(self):
        self.assertIn("não reconhecida", f.executar_ferramenta("inexistente", {}))

    def test_listar_emails_converte_limite(self):
        recebido = {}

        class Falso:
            def listar_emails(self, limite, filtro):
                recebido.update(limite=limite, filtro=filtro)
                return []

        with patch("jarvis.ferramentas._modulo_gerenciador", return_value=Falso()):
            f.executar_ferramenta("listar_emails", {"limite": "5", "filtro": None})
        self.assertEqual(recebido, {"limite": 5, "filtro": None})

    def test_ler_emails_interpreta_remetente_e_assunto(self):
        saida = (
            "De: Fulano <fulano@x.com>\n"
            "Assunto: Olá\n"
            "----------------------------------------\n"
            "De: Beltrano <beltrano@x.com>\n"
            "Assunto: Nota\n"
        )
        concluido = types.SimpleNamespace(returncode=0, stdout=saida, stderr="")
        with patch("jarvis.ferramentas.os.path.exists", return_value=True), patch(
            "jarvis.ferramentas.subprocess.run", return_value=concluido
        ):
            resposta = f.ler_emails()
        self.assertIn("Fulano", resposta)
        self.assertIn("Assunto: Olá", resposta)
        self.assertIn("Beltrano", resposta)

    def test_ler_emails_sem_saida_avisa(self):
        concluido = types.SimpleNamespace(returncode=1, stdout="", stderr="falha")
        with patch("jarvis.ferramentas.os.path.exists", return_value=True), patch(
            "jarvis.ferramentas.subprocess.run", return_value=concluido
        ):
            resposta = f.ler_emails()
        self.assertIn("Não consegui", resposta)


class OpenCode(unittest.TestCase):
    def test_sem_executavel_usa_reserva(self):
        with patch("jarvis.ferramentas.encontrar_opencode", return_value=None), patch(
            "jarvis.cerebro.chamar_reserva", return_value="reserva"
        ):
            self.assertEqual(f.chamar_opencode("oi"), "reserva")

    def test_execucao_bem_sucedida(self):
        saida = types.SimpleNamespace(returncode=0, stdout="  pronto  ", stderr="")
        with patch("jarvis.ferramentas.encontrar_opencode", return_value="opencode"), patch(
            "jarvis.ferramentas.subprocess.run", return_value=saida
        ) as rodar:
            self.assertEqual(f.chamar_opencode("oi"), "pronto")
        argumentos = rodar.call_args[0][0]
        self.assertEqual(argumentos[:3], ["opencode", "run", "-s"])

    def test_codigo_de_erro_cai_na_reserva(self):
        saida = types.SimpleNamespace(returncode=2, stdout="", stderr="falhou feio")
        with patch("jarvis.ferramentas.encontrar_opencode", return_value="opencode"), patch(
            "jarvis.ferramentas.subprocess.run", return_value=saida
        ), patch("jarvis.cerebro.chamar_reserva", return_value="reserva") as reserva:
            self.assertEqual(f.chamar_opencode("oi"), "reserva")
        self.assertIn("falhou feio", reserva.call_args[0][1])

    def test_timeout_cai_na_reserva(self):
        import subprocess

        with patch("jarvis.ferramentas.encontrar_opencode", return_value="opencode"), patch(
            "jarvis.ferramentas.subprocess.run",
            side_effect=subprocess.TimeoutExpired("opencode", 25),
        ), patch("jarvis.cerebro.chamar_reserva", return_value="reserva"):
            self.assertEqual(f.chamar_opencode("oi"), "reserva")

    def test_oserror_tenta_shell(self):
        resultados = [
            OSError("sem permissao"),
            types.SimpleNamespace(returncode=0, stdout="ok", stderr=""),
        ]
        with patch("jarvis.ferramentas.encontrar_opencode", return_value="opencode"), patch(
            "jarvis.ferramentas.subprocess.run", side_effect=resultados
        ) as rodar:
            self.assertEqual(f.chamar_opencode("oi"), "ok")
        self.assertEqual(rodar.call_count, 2)

    def test_oserror_e_shell_falhando_cai_na_reserva(self):
        with patch("jarvis.ferramentas.encontrar_opencode", return_value="opencode"), patch(
            "jarvis.ferramentas.subprocess.run", side_effect=[OSError("x"), RuntimeError("y")]
        ), patch("jarvis.cerebro.chamar_reserva", return_value="reserva"):
            self.assertEqual(f.chamar_opencode("oi"), "reserva")

    def test_saida_vazia_avisa_conclusao(self):
        saida = types.SimpleNamespace(returncode=0, stdout="", stderr="")
        with patch("jarvis.ferramentas.encontrar_opencode", return_value="opencode"), patch(
            "jarvis.ferramentas.subprocess.run", return_value=saida
        ):
            self.assertIn("concluida", f.chamar_opencode("oi"))


class ExecutarAcao(unittest.TestCase):
    def test_noticias_extrai_destaques(self):
        saida = types.SimpleNamespace(
            returncode=0, stdout="1. Primeira\n2. Segunda\n", stderr=""
        )
        with patch("jarvis.ferramentas.subprocess.run", return_value=saida):
            resposta = f.executar_acao("quais as noticias")
        self.assertIn("Primeira", resposta)
        self.assertIn("Segunda", resposta)

    def test_noticias_sem_destaques(self):
        saida = types.SimpleNamespace(returncode=1, stdout="nada", stderr="erro")
        with patch("jarvis.ferramentas.subprocess.run", return_value=saida):
            self.assertIn("Não consegui", f.executar_acao("noticias"))

    def test_email_delega_para_ler_emails(self):
        with patch("jarvis.ferramentas.ler_emails", return_value="lista"):
            self.assertEqual(f.executar_acao("leia meus e-mails"), "lista")

    def test_pedido_generico_vai_ao_opencode(self):
        with patch("jarvis.ferramentas.chamar_opencode", return_value="feito"):
            self.assertEqual(f.executar_acao("crie um arquivo"), "feito")


class ModuloEmail(unittest.TestCase):
    def test_modulo_real_e_carregado(self):
        modulo = f._modulo_gerenciador()
        self.assertTrue(hasattr(modulo, "listar_emails"))

    def _falso(self):
        registros = {}
        modulo = types.SimpleNamespace(
            listar_emails=lambda limite, filtro: registros.update(
                lista=(limite, filtro)
            ) or [],
            ler_conteudo_email=lambda id_email: registros.update(ler=id_email) or "corpo",
            marcar_como_lido=lambda id_email: registros.update(marcar=id_email) or "ok",
            excluir_email=lambda id_email: registros.update(excluir=id_email) or "lixeira",
            enviar_email=lambda destino, assunto, corpo: registros.update(
                envio=(destino, assunto, corpo)
            ) or "enviado",
        )
        return modulo, registros

    def test_ferramentas_de_leitura(self):
        modulo, registros = self._falso()
        with patch("jarvis.ferramentas._modulo_gerenciador", return_value=modulo):
            self.assertEqual(
                f.executar_ferramenta("listar_emails", {"limite": "7"}), []
            )
            self.assertEqual(
                f.executar_ferramenta("ler_conteudo_email", {"id_email": "abc"}), "corpo"
            )
            self.assertEqual(
                f.executar_ferramenta("marcar_como_lido", {"id_email": "abc"}), "ok"
            )
        self.assertEqual(registros["lista"], (7, None))
        self.assertEqual(registros["ler"], "abc")
        self.assertEqual(registros["marcar"], "abc")

    def test_executar_pendente_de_exclusao_e_envio(self):
        modulo, registros = self._falso()
        with patch("jarvis.ferramentas._modulo_gerenciador", return_value=modulo):
            self.assertEqual(f._executar_pendente("excluir_email", {"id_email": 5}), "lixeira")
            self.assertEqual(
                f._executar_pendente(
                    "enviar_email",
                    {"destinatario": "a@b.com", "assunto": "Oi", "corpo": "Texto"},
                ),
                "enviado",
            )
        self.assertEqual(registros["excluir"], "5")
        self.assertEqual(registros["envio"], ("a@b.com", "Oi", "Texto"))

    def test_executar_pendente_generico_vai_ao_opencode(self):
        with patch("jarvis.ferramentas.chamar_opencode", return_value="feito"):
            self.assertEqual(
                f._executar_pendente("delegar_ao_opencode", {"pedido": "liste"}), "feito"
            )

    def test_acao_critica_autorizada_arma_pendencia(self):
        with patch("jarvis.ferramentas.pedido_autoriza_acao", return_value=True), patch(
            "jarvis.ferramentas.registrar_pendencia", return_value="ARMADA"
        ) as armar:
            self.assertEqual(
                f.executar_ferramenta("excluir_email", {"id_email": "1"}), "ARMADA"
            )
        armar.assert_called_once()

    def test_noticias_e_ler_emails_pelas_ferramentas(self):
        with patch("jarvis.ferramentas.executar_acao", return_value="noticias") as acao, patch(
            "jarvis.ferramentas.ler_emails", return_value="emails"
        ):
            self.assertEqual(f.executar_ferramenta("noticias", {}), "noticias")
            self.assertEqual(f.executar_ferramenta("ler_emails", {}), "emails")
        acao.assert_called_once_with("noticias")


class ClassificarConfirmacao(unittest.TestCase):
    def test_confirmacoes(self):
        for texto in ("confirmar", "confirmo", "sim", "pode", "autorizo", "claro"):
            self.assertEqual(f.classificar_confirmacao(texto), "confirmar", texto)

    def test_frases_de_confirmacao(self):
        for texto in ("sim, pode fazer", "tenho certeza", "sim senhor", "ok, pode"):
            self.assertEqual(f.classificar_confirmacao(texto), "confirmar", texto)

    def test_cancelamentos(self):
        for texto in ("cancelar", "não, cancela", "desisto", "deixa pra lá", "para"):
            self.assertEqual(f.classificar_confirmacao(texto), "cancelar", texto)

    def test_negacao_ambigua_nao_cancela(self):
        for texto in ("não sei", "não entendi isso", "talvez", ""):
            self.assertEqual(f.classificar_confirmacao(texto), "", texto)

    def test_frase_longa_nao_confirma(self):
        self.assertEqual(
            f.classificar_confirmacao("sim pode fazer isso agora por favor mesmo"), ""
        )


class ConfirmacaoAvancada(unittest.TestCase):
    def setUp(self):
        f.acao_pendente.update(
            nome=None, argumentos=None, descricao=None, expira=0.0, confirmacoes=0
        )

    def tearDown(self):
        f.acao_pendente.update(
            nome=None, argumentos=None, descricao=None, expira=0.0, confirmacoes=0
        )

    def test_sem_pendencia_nao_trata(self):
        self.assertEqual(f.avancar_confirmacao("confirmar"), (False, ""))

    def test_pendencia_expirada_e_descartada(self):
        f.acao_pendente.update(
            nome="excluir_email", argumentos={}, descricao="x", expira=1.0, confirmacoes=0
        )
        self.assertEqual(f.avancar_confirmacao("confirmar"), (False, ""))
        self.assertIsNone(f.acao_pendente["nome"])

    def test_cancelar_descarta(self):
        f.registrar_pendencia("excluir_email", {"id_email": "1"}, "excluir")
        tratado, resposta = f.avancar_confirmacao("cancelar")
        self.assertTrue(tratado)
        self.assertIn("cancelada", resposta)
        self.assertIsNone(f.acao_pendente["nome"])

    def test_falha_na_execucao_e_informada(self):
        f.registrar_pendencia("excluir_email", {"id_email": "1"}, "excluir")
        f.avancar_confirmacao("confirmar")
        with patch("jarvis.ferramentas._executar_pendente", side_effect=RuntimeError("boom")):
            tratado, resposta = f.avancar_confirmacao("confirmar")
        self.assertTrue(tratado)
        self.assertIn("falhou", resposta)
        self.assertIn("boom", resposta)


class Esquemas(unittest.TestCase):
    def test_ferramentas_gemini(self):
        ferramentas = f.ferramentas_gemini()
        declaracoes = ferramentas[0].function_declarations
        nomes = {item.name for item in declaracoes}
        self.assertIn("noticias", nomes)
        self.assertIn("excluir_email", nomes)
        self.assertEqual(len(declaracoes), 8)

    def test_ferramentas_openai(self):
        ferramentas = f.ferramentas_openai()
        nomes = {item["function"]["name"] for item in ferramentas}
        self.assertIn("listar_emails", nomes)
        self.assertEqual(len(ferramentas), 8)
        enviar = next(item for item in ferramentas if item["function"]["name"] == "enviar_email")
        self.assertEqual(
            set(enviar["function"]["parameters"]["required"]),
            {"destinatario", "assunto", "corpo"},
        )


if __name__ == "__main__":
    unittest.main()
