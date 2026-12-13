"""Normalizacao, respostas locais e divisao de frases."""
import re
import unicodedata
from datetime import datetime


def normalizar(texto):
    sem_acento = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in sem_acento if unicodedata.category(c) != "Mn")


def chave_pergunta(texto):
    return normalizar(texto)[:120]


def limpar_resposta(texto):
    """Remove ANSI e markdown para a fala ficar limpa."""
    limpo = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", " ", texto)
    limpo = re.sub(r"[`*_#>]", " ", limpo)
    limpo = " ".join(limpo.split())
    if not limpo:
        return "Tarefa concluida, senhor."
    return limpo


MESES = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)


def resposta_local(texto):
    """Reply na hora no Python — sem modelo, sem rede, sem espera."""
    t = normalizar(texto).strip().strip("?!. ")
    if t.endswith(" jarvis"):
        t = t[:-7].strip()
    agora = datetime.now()
    if t in ("oi", "ola", "bom dia", "boa tarde", "boa noite", "e ai"):
        return "Olá, senhor. Pronto para ajudar."
    if t in ("como vai", "tudo bem", "como esta", "como vai tudo"):
        return "Estou bem, senhor. À sua disposição."
    if t in ("obrigado", "obrigada", "valeu", "obrigado mesmo"):
        return "À disposição, senhor."
    if t in ("quem e voce", "qual seu nome", "seu nome", "quem eh voce"):
        return "Sou o J.A.R.V.I.S., seu assistente pessoal, senhor."
    if t in ("voce esta online", "esta funcionando", "teste", "vc esta funcionando"):
        return "Estou online e funcional, senhor."
    if t in ("pare", "silencio", "calar", "cala boca", "pare de falar"):
        return "Silêncio, senhor."
    if re.search(r"\b(que horas|horas sao|hora atual|que hora|horas)\b", t):
        if agora.minute == 0:
            return f"São {agora.hour} horas em ponto, senhor."
        return f"São {agora.hour} horas e {agora.minute} minutos, senhor."
    if re.search(r"\b(que dia|data de hoje|data atual|hoje e dia|que data)\b", t):
        return f"Hoje é dia {agora.day} de {MESES[agora.month - 1]} de {agora.year}, senhor."
    conta = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*([+\-*/x])\s*(\d+(?:[.,]\d+)?)", t)
    if conta:
        a = float(conta.group(1).replace(",", "."))
        b = float(conta.group(3).replace(",", "."))
        op = conta.group(2)
        if op == "+":
            valor = a + b
        elif op == "-":
            valor = a - b
        elif op in ("*", "x"):
            valor = a * b
        elif b != 0:
            valor = a / b
        else:
            return "Divisão por zero não dá, senhor."
        if valor == int(valor):
            valor = int(valor)
        return f"É {valor}, senhor."
    return None


def dividir_frases(texto):
    """Separa frases reais (ignora siglas como J.A.R.V.I.S. ou Sr.) para não picotar o TTS."""
    # Protege siglas com pontos (ex: J.A.R.V.I.S. -> JARVIS)
    limpo = re.sub(r"\b([A-Za-z])\.(?=[A-Za-z]\b|\s|$)", r"\1", texto)
    # Se a resposta toda tiver menos de 220 caracteres, gera 1 único áudio (muito mais rápido)
    if len(limpo.strip()) <= 220:
        return ([limpo.strip()], "") if limpo.strip() else ([], "")
    partes = re.split(r"(?<=[.!?])\s+", limpo.strip())
    return [p.strip() for p in partes if p.strip()], ""
