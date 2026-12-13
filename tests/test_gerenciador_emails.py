"""Testes do gerenciador de e-mails: API do Gmail, IDs estaveis e lixeira.

Roda com: python -m unittest discover -s tests -v
Nao toca na rede: substitui o servico do Gmail por um duble em memoria.
"""

import base64
import os
import sys
import unittest
from email import message_from_bytes

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "meu_projeto_ia 02"))

import gerenciador_emails as g  # noqa: E402


def _mensagem_api(id_msg="abc123", assunto="Assunto de teste", remetente="remetente@exemplo.com",
                  corpo="Ola", data=1700000000000):
    cabecalhos = [{"name": "From", "value": remetente}]
    if assunto is not None:
        cabecalhos.append({"name": "Subject", "value": assunto})
    return {
        "id": id_msg,
        "internalDate": str(data),
        "payload": {
            "mimeType": "text/plain",
            "headers": cabecalhos,
            "body": {"data": base64.urlsafe_b64encode(corpo.encode("utf-8")).decode()},
        },
    }


class FakeExec:
    def __init__(self, valor):
        self.valor = valor

    def execute(self):
        return self.valor


class FakeMessages:
    def __init__(self, mensagens):
        self.mensagens = mensagens
        self.chamadas = []

    def list(self, **kwargs):
        self.chamadas.append(("list", kwargs))
        return FakeExec({"messages": [{"id": m["id"]} for m in self.mensagens]})

    def get(self, **kwargs):
        self.chamadas.append(("get", kwargs))
        return FakeExec(next(m for m in self.mensagens if m["id"] == kwargs["id"]))

    def modify(self, **kwargs):
        self.chamadas.append(("modify", kwargs))
        return FakeExec({})

    def send(self, **kwargs):
        self.chamadas.append(("send", kwargs))
        return FakeExec({"id": "enviado1"})


class FakeUsers:
    def __init__(self, mensagens):
        self._messages = FakeMessages(mensagens)

    def messages(self):
        return self._messages


class FakeService:
    def __init__(self, mensagens):
        self._users = FakeUsers(mensagens)

    def users(self):
        return self._users


class GerenciadorPorAPI(unittest.TestCase):
    def setUp(self):
        self.servico = FakeService([
            _mensagem_api("aaa", "Antigo", data=1),
            _mensagem_api("bbb", "Recente", data=2),
        ])
        g._servico = lambda: self.servico
        self.mensagens = self.servico.users().messages()

    def test_listar_ordena_do_mais_novo_e_devolve_id_texto(self):
        lista = g.listar_emails(limite=10)
        self.assertEqual([e["id"] for e in lista], ["bbb", "aaa"])
        self.assertTrue(all(isinstance(e["id"], str) for e in lista))

    def test_listar_le_corpo_e_cabecalhos(self):
        lista = g.listar_emails(limite=10)
        self.assertEqual(lista[0]["assunto"], "Recente")
        self.assertEqual(lista[0]["corpo"], "Ola")

    def test_listar_passa_filtro_para_a_busca(self):
        g.listar_emails(limite=5, filtro="nota fiscal")
        chamada = next(c for c in self.mensagens.chamadas if c[0] == "list")
        self.assertEqual(chamada[1]["q"], "nota fiscal")
        self.assertEqual(chamada[1]["maxResults"], 5)

    def test_ler_conteudo_por_id_texto(self):
        info = g.ler_conteudo_email("bbb")
        self.assertEqual(info["id"], "bbb")
        self.assertIn(("get", {"userId": "me", "id": "bbb", "format": "full"}), self.mensagens.chamadas)

    def test_marcar_lido_remove_unread(self):
        g.marcar_como_lido("aaa")
        chamada = next(c for c in self.mensagens.chamadas if c[0] == "modify")
        self.assertEqual(chamada[1]["body"], {"removeLabelIds": ["UNREAD"]})

    def test_excluir_move_para_lixeira_sem_apagar(self):
        g.excluir_email("bbb")
        chamada = next(c for c in self.mensagens.chamadas if c[0] == "modify")
        self.assertEqual(chamada[1]["body"]["addLabelIds"], ["TRASH"])
        self.assertNotIn("delete", str(chamada[1]).lower())

    def test_enviar_monta_mensagem_base64(self):
        g.enviar_email("destino@exemplo.com", "Oi", "Corpo")
        chamada = next(c for c in self.mensagens.chamadas if c[0] == "send")
        bruto = base64.urlsafe_b64decode(chamada[1]["body"]["raw"])
        msg = message_from_bytes(bruto)
        self.assertEqual(msg["To"], "destino@exemplo.com")
        self.assertEqual(msg["Subject"], "Oi")

    def test_assunto_ausente_nao_quebra(self):
        self.servico = FakeService([_mensagem_api("ccc", None)])
        g._servico = lambda: self.servico
        lista = g.listar_emails(limite=1)
        self.assertEqual(lista[0]["assunto"], "")

    def test_sem_token_orienta_autorizar(self):
        original = g.ARQUIVO_TOKEN
        g.ARQUIVO_TOKEN = os.path.join(RAIZ, "token_que_nao_existe.json")
        try:
            with self.assertRaises(RuntimeError) as contexto:
                g._carregar_credenciais()
            self.assertIn("autorizar_gmail.py", str(contexto.exception))
        finally:
            g.ARQUIVO_TOKEN = original


if __name__ == "__main__":
    unittest.main()
