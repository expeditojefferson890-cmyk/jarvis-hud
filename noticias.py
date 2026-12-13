"""Boletim de noticias do JARVIS — RSS oficial, sem dependencias externas.

Uso:
    python noticias.py

Imprime os 5 destaques mais relevantes de Brasil/Mundo, Tecnologia/IA e Ceara.
"""

import gzip
import html
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ATOM = "{http://www.w3.org/2005/Atom}"

FEEDS = [
    {
        "categoria": "BRASIL",
        "urls": [
            "https://news.google.com/rss/search?q=Brasil&hl=pt-BR&gl=BR&ceid=BR:pt-419",
            "https://g1.globo.com/rss/g1/brasil/",
        ],
    },
    {
        "categoria": "MUNDO",
        "urls": [
            "https://news.google.com/rss/search?q=Mundo&hl=pt-BR&gl=BR&ceid=BR:pt-419",
            "https://g1.globo.com/rss/g1/mundo/",
        ],
    },
    {
        "categoria": "TECNOLOGIA/IA",
        "urls": [
            "https://news.google.com/rss/search?q=inteligencia+artificial&hl=pt-BR&gl=BR&ceid=BR:pt-419",
            "https://www.theverge.com/rss/index.xml",
        ],
    },
    {
        "categoria": "CEARA",
        "urls": [
            "https://news.google.com/rss/search?q=Ceara&hl=pt-BR&gl=BR&ceid=BR:pt-419",
            "https://g1.globo.com/rss/g1/ceara/",
        ],
    },
]

PALAVRAS_RELEVANTES = (
    "urgente", "alerta", "grave", "crise", "acidente", "morte", "morre",
    "incendio", "enchente", "violencia", "eleicao", "decisao", "justica",
    "inteligencia artificial", " artificial", "gpt", "openai", "google",
    "microsoft", "apple", "nvidia", "chip", "hack", "golpe", "ceara",
    "fortaleza", "brasil", "lula", "guerra", "clima", "chuvas",
)


def normalizar(texto):
    sem_acento = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in sem_acento if unicodedata.category(c) != "Mn")


def limpar(texto):
    return " ".join(html.unescape(texto or "").split()).strip()


def _parse_feed(dados):
    """Interpreta RSS ou Atom ja baixado; separado para permitir teste offline."""
    raiz = ET.fromstring(dados)

    noticias = []
    for item in raiz.findall(".//item"):
        titulo = limpar(item.findtext("title"))
        if not titulo:
            continue
        fonte = limpar(item.findtext("source")) or "RSS"
        # Google News repete a fonte no fim do titulo; remove a duplicata.
        if titulo.endswith(" - " + fonte):
            titulo = titulo[: -(len(fonte) + 3)].strip()
        noticias.append({
            "titulo": titulo,
            "link": limpar(item.findtext("link")),
            "data": item.findtext("pubDate") or "",
            "fonte": fonte,
        })

    for entry in raiz.findall(".//" + ATOM + "entry"):
        titulo = limpar(entry.findtext(ATOM + "title"))
        if not titulo:
            continue
        publicado = entry.findtext(ATOM + "published") or entry.findtext(ATOM + "updated") or ""
        noticias.append({
            "titulo": titulo,
            "link": (entry.find(ATOM + "link").get("href") if entry.find(ATOM + "link") is not None else ""),
            "data": publicado,
            "fonte": "RSS",
        })
    return noticias


def buscar(url):
    """Baixa um feed e devolve uma lista de noticias padronizadas."""
    pedido = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (JARVIS RSS Reader)",
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
        },
    )
    with urllib.request.urlopen(pedido, timeout=15) as resposta:
        dados = resposta.read()
        if resposta.headers.get("Content-Encoding") == "gzip":
            dados = gzip.decompress(dados)
    return _parse_feed(dados)


def idade_horas(data):
    if not data:
        return 999
    try:
        try:
            momento = parsedate_to_datetime(data)
        except (TypeError, ValueError):
            momento = datetime.fromisoformat(data.replace("Z", "+00:00"))
        if momento.tzinfo is None:
            momento = momento.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - momento).total_seconds() / 3600)
    except Exception:
        return 999


def pontuar(noticia):
    """Quanto mais recente e mais relevante o assunto, maior a nota."""
    horas = idade_horas(noticia["data"])
    nota = max(0.0, 50.0 - horas * 1.5)
    alvo = normalizar(noticia["titulo"])
    for palavra in PALAVRAS_RELEVANTES:
        if normalizar(palavra) in alvo:
            nota += 8
    return nota


def coletar():
    agrupado = []
    for bloco in FEEDS:
        noticias = []
        for url in bloco["urls"]:
            try:
                noticias = buscar(url)
            except Exception as erro:
                print(f"[noticias] {bloco['categoria']}: {erro}", file=sys.stderr)
            if noticias:
                break
        for noticia in noticias:
            noticia["categoria"] = bloco["categoria"]
            noticia["nota"] = pontuar(noticia)
        agrupado.append((bloco["categoria"], noticias))

    vistos = set()
    for categoria, noticias in agrupado:
        noticias.sort(key=lambda n: n["nota"], reverse=True)
        unicas = []
        for noticia in noticias:
            chave = normalizar(noticia["titulo"])[:80]
            if chave in vistos:
                continue
            vistos.add(chave)
            unicas.append(noticia)
        yield categoria, unicas


def destaques(quantidade=5):
    """Escolhe ate 5 manchetes, respeitando a variedade de categorias."""
    por_categoria = dict(coletar())
    categorias = [bloco["categoria"] for bloco in FEEDS]
    escolhidas = []
    for rodada in range(3):
        for categoria in categorias:
            if len(escolhidas) >= quantidade:
                return escolhidas
            itens = por_categoria.get(categoria, [])
            if rodada < len(itens):
                escolhidas.append(itens[rodada])
    return escolhidas[:quantidade]


def main():
    manchetes = destaques(5)
    if not manchetes:
        print("Nao consegui buscar noticias agora, senhor.")
        return
    for indice, noticia in enumerate(manchetes, 1):
        titulo = noticia["titulo"]
        if len(titulo) > 150:
            titulo = titulo[:147].rsplit(" ", 1)[0] + "..."
        print(f"{indice}. [{noticia['categoria']}] {titulo} — {noticia['fonte']}")


if __name__ == "__main__":
    main()
