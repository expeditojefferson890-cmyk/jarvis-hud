"""Testes do boletim de noticias: parsing RSS/Atom, idade e pontuacao, sem rede."""

import gzip
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import noticias as n  # noqa: E402

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:atom="http://www.w3.org/2005/Atom" version="2.0">
  <channel>
    <item>
      <title>Brasil avanca em tecnologia - G1</title>
      <link>https://exemplo.com/1</link>
      <pubDate>Sat, 12 Dec 2026 12:00:00 GMT</pubDate>
      <source>G1</source>
    </item>
    <item>
      <title>Sem fonte conhecida</title>
      <link>https://exemplo.com/2</link>
    </item>
    <item>
      <title></title>
    </item>
  </channel>
</rss>
"""

ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Noticia em Atom</title>
    <link href="https://exemplo.com/atom"/>
    <updated>2026-12-12T10:00:00Z</updated>
  </entry>
</feed>
"""


class Parsing(unittest.TestCase):
    def test_normalizar_remove_acento(self):
        self.assertEqual(n.normalizar("Ceará e Ação"), "ceara e acao")

    def test_limpar_remove_espacos_e_entidades(self):
        self.assertEqual(n.limpar("  Olá &amp;   mundo  "), "Olá & mundo")
        self.assertEqual(n.limpar(None), "")

    def test_rss_remove_fonte_duplicada(self):
        itens = n._parse_feed(RSS)
        self.assertEqual(len(itens), 2)
        self.assertEqual(itens[0]["titulo"], "Brasil avanca em tecnologia")
        self.assertEqual(itens[0]["fonte"], "G1")
        self.assertEqual(itens[1]["fonte"], "RSS")
        self.assertEqual(itens[1]["data"], "")

    def test_atom(self):
        itens = n._parse_feed(ATOM)
        self.assertEqual(itens[0]["titulo"], "Noticia em Atom")
        self.assertEqual(itens[0]["link"], "https://exemplo.com/atom")
        self.assertEqual(itens[0]["data"], "2026-12-12T10:00:00Z")

    def test_buscar_descompacta_gzip(self):
        class Resposta:
            headers = {"Content-Encoding": "gzip"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return gzip.compress(RSS.encode("utf-8"))

        with patch("noticias.urllib.request.urlopen", return_value=Resposta()):
            itens = n.buscar("https://exemplo.com/rss")
        self.assertEqual(len(itens), 2)


class IdadeEPontuacao(unittest.TestCase):
    def test_data_ausente_conta_como_antiga(self):
        self.assertEqual(n.idade_horas(""), 999)

    def test_data_invalida_conta_como_antiga(self):
        self.assertEqual(n.idade_horas("nao e data"), 999)

    def test_data_recente_tem_poucas_horas(self):
        agora = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
        self.assertLess(n.idade_horas(agora), 1.0)

    def test_iso_com_z(self):
        momento = (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertAlmostEqual(n.idade_horas(momento), 2.0, delta=0.2)

    def test_mais_recente_pontua_mais(self):
        recente = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
        antiga = (datetime.now(timezone.utc) - timedelta(days=10)).strftime(
            "%a, %d %b %Y %H:%M:%S GMT"
        )
        titulo = "Noticia comum"
        self.assertGreater(
            n.pontuar({"titulo": titulo, "data": recente}),
            n.pontuar({"titulo": titulo, "data": antiga}),
        )

    def test_palavra_relevante_aumenta_nota(self):
        data = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
        comum = n.pontuar({"titulo": "Assunto qualquer", "data": data})
        relevante = n.pontuar({"titulo": "Nova inteligencia artificial no Brasil", "data": data})
        self.assertGreater(relevante, comum)


if __name__ == "__main__":
    unittest.main()
