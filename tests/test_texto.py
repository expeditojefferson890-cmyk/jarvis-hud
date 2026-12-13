"""Testes das respostas locais, normalizacao e divisao de frases."""

import os
import sys
import unittest
from datetime import datetime
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import texto as t  # noqa: E402


class TextoBasico(unittest.TestCase):
    def test_normalizar_remove_acento_e_caixa(self):
        self.assertEqual(t.normalizar("Ódio à Ação"), "odio a acao")

    def test_chave_pergunta_limita_a_120(self):
        self.assertEqual(len(t.chave_pergunta("a" * 300)), 120)

    def test_limpar_resposta_remove_ansi_e_markdown(self):
        limpo = t.limpar_resposta("\x1b[31m**olá** `senhor`\x1b[0m")
        self.assertEqual(limpo, "olá senhor")

    def test_limpar_resposta_vazia(self):
        self.assertEqual(t.limpar_resposta("   "), "Tarefa concluida, senhor.")


class RespostasLocais(unittest.TestCase):
    def setUp(self):
        self.agora = datetime(2026, 12, 12, 15, 30)
        self.patch = patch("jarvis.texto.datetime")
        self.fake = self.patch.start()
        self.fake.now.return_value = self.agora

    def tearDown(self):
        self.patch.stop()

    def test_saudacoes(self):
        self.assertIn("Olá", t.resposta_local("oi"))
        self.assertIn("disposição", t.resposta_local("obrigado"))
        self.assertIn("J.A.R.V.I.S.", t.resposta_local("quem é você"))

    def test_horas(self):
        self.assertEqual(t.resposta_local("que horas são"), "São 15 horas e 30 minutos, senhor.")

    def test_horas_em_ponto(self):
        self.fake.now.return_value = datetime(2026, 12, 12, 9, 0)
        self.assertEqual(t.resposta_local("que horas são"), "São 9 horas em ponto, senhor.")

    def test_data(self):
        self.assertEqual(
            t.resposta_local("que dia é hoje"),
            "Hoje é dia 12 de dezembro de 2026, senhor.",
        )

    def test_conta(self):
        self.assertEqual(t.resposta_local("2 + 3"), "É 5, senhor.")
        self.assertEqual(t.resposta_local("10 / 4"), "É 2.5, senhor.")

    def test_divisao_por_zero(self):
        self.assertIn("Divisão por zero", t.resposta_local("10 / 0"))

    def test_silencio(self):
        self.assertEqual(t.resposta_local("pare"), "Silêncio, senhor.")

    def test_desconhecida_retorna_none(self):
        self.assertIsNone(t.resposta_local("conte uma piada"))


class DividirFrases(unittest.TestCase):
    def test_frase_curta_fica_inteira(self):
        frases, resto = t.dividir_frases("Olá, senhor.")
        self.assertEqual(frases, ["Olá, senhor."])
        self.assertEqual(resto, "")

    def test_frase_longa_e_dividida(self):
        longa = (
            "A primeira frase é longa o suficiente para passar do limite e ainda continua "
            "por mais algumas palavras para garantir que o texto todo passe de duzentos e "
            "vinte caracteres com facilidade. A segunda frase também é longa e precisa ser "
            "separada corretamente, com informação suficiente para valer um áudio próprio. "
            "A terceira frase fecha o texto com uma conclusão clara e objetiva."
        )
        frases, _ = t.dividir_frases(longa)
        self.assertGreaterEqual(len(frases), 2)

    def test_siglas_nao_sao_picotadas(self):
        frases, _ = t.dividir_frases("O Sr. Stark e o J.A.R.V.I.S. estão aqui.")
        self.assertIn("JARVIS", frases[0])
        self.assertNotIn("J.A.R.V.I.S.", frases[0])

    def test_texto_vazio(self):
        self.assertEqual(t.dividir_frases("   "), ([], ""))


if __name__ == "__main__":
    unittest.main()
