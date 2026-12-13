"""Gerenciador de e-mails do Gmail por OAuth2 e API oficial.

Identificadores: o Gmail usa IDs de mensagem em texto (nao numero de sequencia),
que permanecem estaveis mesmo depois de exclusoes.

Autorizacao: o token fica em token.json; se nao existir, rode
    python autorizar_gmail.py
uma vez, no terminal, para abrir o navegador.
"""

import base64
import html
import os
import re
import threading
from email.header import decode_header
from email.mime.text import MIMEText

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

PASTA = os.path.dirname(os.path.abspath(__file__))
ARQUIVO_CREDENCIAIS = os.path.join(PASTA, "credentials.json")
ARQUIVO_TOKEN = os.path.join(PASTA, "token.json")

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
]

_lock = threading.Lock()
_servico_cache = None


def _carregar_credenciais():
    if not os.path.exists(ARQUIVO_TOKEN):
        raise RuntimeError(
            "Autorizacao do Gmail pendente, senhor. Rode uma vez: "
            "python autorizar_gmail.py"
        )
    credenciais = Credentials.from_authorized_user_file(ARQUIVO_TOKEN, SCOPES)
    if not credenciais.valid:
        if credenciais.expired and credenciais.refresh_token:
            credenciais.refresh(Request())
            with open(ARQUIVO_TOKEN, "w", encoding="utf-8") as destino:
                destino.write(credenciais.to_json())
        else:
            raise RuntimeError(
                "Autorizacao do Gmail expirada ou revogada. Rode: "
                "python autorizar_gmail.py"
            )
    return credenciais


def _servico():
    global _servico_cache
    with _lock:
        if _servico_cache is None:
            _servico_cache = build(
                "gmail", "v1", credentials=_carregar_credenciais(), cache_discovery=False
            )
        return _servico_cache


def _executar(pedido, tentativas=3):
    """Executa com retry/backoff do googleapiclient em falhas temporarias."""
    return pedido.execute(num_retries=tentativas)


def _texto_cabecalho(valor):
    """Decodifica cabecalhos com acentos e tolera cabecalho ausente."""
    if not valor:
        return ""
    try:
        partes = decode_header(str(valor))
    except Exception:
        return str(valor)
    saida = []
    for trecho, codificacao in partes:
        if isinstance(trecho, bytes):
            saida.append(trecho.decode(codificacao or "utf-8", errors="ignore"))
        else:
            saida.append(str(trecho))
    return "".join(saida)


def _cabecalhos(payload):
    return {
        str(item.get("name", "")).lower(): item.get("value", "")
        for item in payload.get("headers", [])
    }


def _charset(payload):
    for parte in str(payload.get("headers", [])).split(";"):
        if "charset=" in parte.lower():
            return parte.split("=")[-1].strip('" ').strip()
    return "utf-8"


def _corpo_texto(payload):
    """Primeiro text/plain da mensagem; se so houver HTML, converte para texto."""
    texto = _corpo_por_mime(payload, "text/plain")
    if texto:
        return texto
    html_bruto = _corpo_por_mime(payload, "text/html")
    return _html_para_texto(html_bruto) if html_bruto else ""


def _corpo_por_mime(payload, mime):
    if not payload:
        return ""
    if payload.get("mimeType") == mime and not payload.get("filename"):
        dados = payload.get("body", {}).get("data")
        if dados:
            try:
                bruto = base64.urlsafe_b64decode(dados.encode("utf-8"))
                return bruto.decode(_charset(payload), errors="ignore")
            except Exception:
                return ""
    for parte in payload.get("parts", []) or []:
        texto = _corpo_por_mime(parte, mime)
        if texto:
            return texto
    return ""


def _html_para_texto(texto):
    """Remove tags e script/style, preservando quebras de linha legiveis."""
    sem_scripts = re.sub(r"(?is)<(script|style).*?</\1>", " ", texto)
    com_quebras = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</tr>", "\n", sem_scripts)
    sem_tags = re.sub(r"(?s)<[^>]+>", " ", com_quebras)
    limpo = html.unescape(sem_tags)
    return "\n".join(" ".join(linha.split()) for linha in limpo.splitlines() if linha.strip())


def _detalhes(mensagem):
    payload = mensagem.get("payload", {})
    cabecalhos = _cabecalhos(payload)
    return {
        "remetente": _texto_cabecalho(cabecalhos.get("from")),
        "assunto": _texto_cabecalho(cabecalhos.get("subject")),
        "corpo": _corpo_texto(payload),
    }


def _traduzir_erro(erro):
    status = getattr(getattr(erro, "resp", None), "status", None)
    if status == 403:
        return (
            "O Gmail recusou o acesso. Verifique se a Gmail API esta ativa no "
            "Google Cloud e se a conta autorizou os escopos."
        )
    if status == 401:
        return "Credencial do Gmail invalida ou expirada. Rode: python autorizar_gmail.py"
    if status == 429:
        return "Cota do Gmail temporariamente esgotada. Aguarde alguns instantes e tente de novo."
    if isinstance(status, int) and status >= 500:
        return "O Gmail esta instavel no momento. Tente de novo em alguns instantes."
    return f"Falha ao falar com o Gmail: {erro}"


def listar_emails(limite=10, filtro=None):
    """Lista os e-mails mais recentes da INBOX, do mais novo para o mais antigo."""
    try:
        servico = _servico()
        consulta = {
            "userId": "me",
            "labelIds": ["INBOX"],
            "maxResults": min(max(int(limite or 10), 1), 50),
        }
        if filtro:
            consulta["q"] = str(filtro)
        resposta = _executar(servico.users().messages().list(**consulta))
        mensagens = resposta.get("messages", [])
        resultado = []
        for resumo in mensagens:
            completa = _executar(
                servico.users()
                .messages()
                .get(userId="me", id=resumo["id"], format="full")
            )
            info = _detalhes(completa)
            info["id"] = str(completa.get("id") or resumo["id"])
            info["_data"] = int(completa.get("internalDate", 0) or 0)
            resultado.append(info)
        resultado.sort(key=lambda item: item["_data"], reverse=True)
        for item in resultado:
            item.pop("_data", None)
        return resultado
    except HttpError as erro:
        raise RuntimeError(_traduzir_erro(erro)) from erro


def ler_conteudo_email(id_email):
    """Retorna remetente, assunto e corpo completo de um e-mail, pelo ID do Gmail."""
    try:
        completa = _executar(
            _servico()
            .users()
            .messages()
            .get(userId="me", id=str(id_email), format="full")
        )
    except HttpError as erro:
        raise RuntimeError(_traduzir_erro(erro)) from erro
    info = _detalhes(completa)
    info["id"] = str(completa.get("id") or id_email)
    return info


def marcar_como_lido(id_email):
    """Remove o rotulo UNREAD (marca como lido)."""
    try:
        _executar(_servico().users().messages().modify(
            userId="me", id=str(id_email), body={"removeLabelIds": ["UNREAD"]}
        ))
    except HttpError as erro:
        raise RuntimeError(_traduzir_erro(erro)) from erro
    return f"E-mail {id_email} marcado como lido."


def excluir_email(id_email):
    """Move o e-mail para a lixeira do Gmail. Nunca apaga em definitivo."""
    try:
        _executar(_servico().users().messages().modify(
            userId="me",
            id=str(id_email),
            body={"addLabelIds": ["TRASH"], "removeLabelIds": ["INBOX", "UNREAD"]},
        ))
    except HttpError as erro:
        raise RuntimeError(_traduzir_erro(erro)) from erro
    return f"E-mail {id_email} movido para a lixeira."


def enviar_email(destinatario, assunto, corpo):
    """Envia um e-mail pela API do Gmail."""
    if "@" not in str(destinatario or ""):
        raise ValueError("Destinatario de e-mail invalido.")
    from config import carregar_env

    carregar_env()
    remetente = os.environ.get("GMAIL_EMAIL", "me")
    msg = MIMEText(corpo, "plain", "utf-8")
    msg["Subject"] = assunto
    msg["From"] = remetente
    msg["To"] = destinatario
    bruto = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
    try:
        _executar(_servico().users().messages().send(
            userId="me", body={"raw": bruto}
        ))
    except HttpError as erro:
        raise RuntimeError(_traduzir_erro(erro)) from erro
    return f"E-mail enviado para {destinatario}."
