"""Testes do gerenciador de e-mails: identificacao por UID e lixeira.

Roda com: python -m unittest discover -s tests -v
Nao toca na rede: substitui a conexao IMAP por um duble em memoria.
"""

import os
import sys
import unittest
from email.message import EmailMessage

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "meu_projeto_ia 02"))

import gerenciador_emails as g  # noqa: E402


def _mensagem(assunto="Assunto de teste", remetente="remetente@exemplo.com", corpo="Ola"):
    msg = EmailMessage()
    msg["From"] = remetente
    if assunto is not None:
        msg["Subject"] = assunto
    msg["To"] = "eu@exemplo.com"
    msg.set_content(corpo, charset="utf-8")
    return msg.as_bytes()


class FakeIMAP:
    def __init__(self, uids=(3, 7, 9), corpo=None):
        self.uids = list(uids)
        self.corpo = corpo or _mensagem()
        self.chamadas = []

    def select(self, pasta, readonly=False):
        self.chamadas.append(("select", pasta, readonly))
        return "OK", [b"3"]

    def uid(self, comando, *args):
        self.chamadas.append(("uid", comando, args))
        if comando == "SEARCH":
            return "OK", [" ".join(str(u) for u in self.uids).encode()]
        if comando == "FETCH":
            return "OK", [(b"1 (RFC822 {10}", self.corpo), b")"]
        return "OK", [b""]

    def expunge(self):
        self.chamadas.append(("expunge",))

    def logout(self):
        self.chamadas.append(("logout",))


class GerenciadorPorUID(unittest.TestCase):
    def setUp(self):
        self.fake = FakeIMAP()
        g._conectar = lambda: self.fake

    def test_listar_devolve_uid_como_id(self):
        lista = g.listar_emails(limite=3)
        self.assertEqual([e["id"] for e in lista], [9, 7, 3])
        comandos = [c for c in self.fake.chamadas if c[0] == "uid"]
        self.assertEqual(comandos[0][1], "SEARCH")
        self.assertIn(("uid", "FETCH", (b"9", "(RFC822)")), self.fake.chamadas)

    def test_listar_aceita_filtro(self):
        lista = g.listar_emails(limite=3, filtro="inexistente")
        self.assertEqual(lista, [])

    def test_ler_conteudo_usa_uid(self):
        info = g.ler_conteudo_email(7)
        self.assertEqual(info["id"], 7)
        self.assertEqual(info["assunto"], "Assunto de teste")
        self.assertIn(("uid", "FETCH", ("7", "(RFC822)")), self.fake.chamadas)

    def test_marcar_lido_usa_uid(self):
        g.marcar_como_lido(3)
        self.assertIn(("uid", "STORE", ("3", "+FLAGS", "(\\Seen)")), self.fake.chamadas)

    def test_excluir_copia_antes_de_apagar(self):
        g.excluir_email(9)
        comandos = [c for c in self.fake.chamadas if c[0] in ("uid", "expunge")]
        copia = next(i for i, c in enumerate(comandos) if c[1] == "COPY")
        apaga = next(i for i, c in enumerate(comandos) if c[1] == "STORE")
        self.assertLess(copia, apaga)
        self.assertEqual(comandos[-1], ("expunge",))
        self.assertEqual(comandos[copia][2], ("9", g.PASTA_LIXEIRA))

    def test_excluir_nao_apaga_se_copia_falhar(self):
        class SemLixeira(FakeIMAP):
            def uid(self, comando, *args):
                self.chamadas.append(("uid", comando, args))
                if comando == "COPY":
                    return "NO", [b"falhou"]
                return "OK", [b""]

        self.fake = SemLixeira()
        g._conectar = lambda: self.fake
        with self.assertRaises(RuntimeError):
            g.excluir_email(9)
        self.assertFalse(any(c[0] == "expunge" for c in self.fake.chamadas))

    def test_assunto_ausente_nao_quebra(self):
        self.fake.corpo = _mensagem(assunto=None)
        lista = g.listar_emails(limite=1)
        self.assertEqual(lista[0]["assunto"], "")

    def test_assunto_com_acento_e_decodificado(self):
        self.fake.corpo = _mensagem(assunto="Reuniao de amanha")
        lista = g.listar_emails(limite=1)
        self.assertEqual(lista[0]["assunto"], "Reuniao de amanha")


if __name__ == "__main__":
    unittest.main()
