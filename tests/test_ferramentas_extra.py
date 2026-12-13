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


if __name__ == "__main__":
    unittest.main()
