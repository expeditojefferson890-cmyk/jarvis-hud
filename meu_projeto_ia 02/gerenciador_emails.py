"""Gerenciador de e-mails do Gmail por OAuth2 e API oficial.

Identificadores: o Gmail usa IDs de mensagem em texto (nao numero de sequencia),
que permanecem estaveis mesmo depois de exclusoes.

Autorizacao: o token fica em token.json; se nao existir, rode
    python autorizar_gmail.py
uma vez, no terminal, para abrir o navegador.
"""

import base64
import os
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
    """Primeiro text/plain da mensagem, ignorando anexos e respeitando o charset."""
    if not payload:
        return ""
    if payload.get("mimeType") == "text/plain":
        dados = payload.get("body", {}).get("data")
        if dados:
            try:
                bruto = base64.urlsafe_b64decode(dados.encode("utf-8"))
                return bruto.decode(_charset(payload), errors="ignore")
            except Exception:
                return ""
    for parte in payload.get("parts", []) or []:
        texto = _corpo_texto(parte)
        if texto:
            return texto
    return ""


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
    return f"Falha ao falar com o Gmail: {erro}"


def listar_emails(limite=10, filtro=None):
    """Lista os e-mails mais recentes da INBOX, do mais novo para o mais antigo."""
    try:
        servico = _servico()
        consulta = {
            "userId": "me",
            "labelIds": ["INBOX"],
            "maxResults": int(limite) if limite else 10,
        }
        if filtro:
            consulta["q"] = str(filtro)
        resposta = servico.users().messages().list(**consulta).execute()
        mensagens = resposta.get("messages", [])
        resultado = []
        for resumo in mensagens:
            completa = (
                servico.users()
                .messages()
                .get(userId="me", id=resumo["id"], format="full")
                .execute()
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
        completa = (
            _servico()
            .users()
            .messages()
            .get(userId="me", id=str(id_email), format="full")
            .execute()
        )
    except HttpError as erro:
        raise RuntimeError(_traduzir_erro(erro)) from erro
    info = _detalhes(completa)
    info["id"] = str(completa.get("id") or id_email)
    return info


def marcar_como_lido(id_email):
    """Remove o rotulo UNREAD (marca como lido)."""
    try:
        _servico().users().messages().modify(
            userId="me", id=str(id_email), body={"removeLabelIds": ["UNREAD"]}
        ).execute()
    except HttpError as erro:
        raise RuntimeError(_traduzir_erro(erro)) from erro
    return f"E-mail {id_email} marcado como lido."


def excluir_email(id_email):
    """Move o e-mail para a lixeira do Gmail. Nunca apaga em definitivo."""
    try:
        _servico().users().messages().modify(
            userId="me",
            id=str(id_email),
            body={"addLabelIds": ["TRASH"], "removeLabelIds": ["INBOX", "UNREAD"]},
        ).execute()
    except HttpError as erro:
        raise RuntimeError(_traduzir_erro(erro)) from erro
    return f"E-mail {id_email} movido para a lixeira."


def enviar_email(destinatario, assunto, corpo):
    """Envia um e-mail pela API do Gmail."""
    from config import carregar_env

    carregar_env()
    remetente = os.environ.get("GMAIL_EMAIL", "me")
    msg = MIMEText(corpo, "plain", "utf-8")
    msg["Subject"] = assunto
    msg["From"] = remetente
    msg["To"] = destinatario
    bruto = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
    try:
        _servico().users().messages().send(
            userId="me", body={"raw": bruto}
        ).execute()
    except HttpError as erro:
        raise RuntimeError(_traduzir_erro(erro)) from erro
    return f"E-mail enviado para {destinatario}."
