import imaplib
import smtplib
import os
import email
from email.header import decode_header
from email.mime.text import MIMEText

from config import carregar_env

carregar_env()
EMAIL = os.environ.get("GMAIL_EMAIL", "")
SENHA_APP = os.environ.get("GMAIL_APP_PASSWORD", "")

# UID (identificador estavel) em vez de numero de sequencia: o numero muda
# depois de qualquer exclusao, e apagar o e-mail errado nao tem volta.
FONTE = os.environ.get("GMAIL_PASTA", "INBOX")
PASTA_LIXEIRA = os.environ.get("GMAIL_LIXEIRA", "[Gmail]/Trash")


def _conectar():
    mail = imaplib.IMAP4_SSL("imap.gmail.com")
    mail.login(EMAIL, SENHA_APP)
    return mail


def _abrir_caixa(mail, pasta=FONTE):
    status, dados = mail.select(pasta, readonly=False)
    if status != "OK":
        raise RuntimeError(f"Nao consegui abrir a pasta {pasta}.")
    return dados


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


def _corpo_texto(msg):
    """Extrai o primeiro trecho text/plain, respeitando o charset declarado."""
    try:
        if msg.is_multipart():
            for parte in msg.walk():
                if parte.get_content_type() != "text/plain":
                    continue
                if "attachment" in str(parte.get("Content-Disposition") or ""):
                    continue
                bruto = parte.get_payload(decode=True) or b""
                return bruto.decode(parte.get_content_charset() or "utf-8", errors="ignore")
            return ""
        bruto = msg.get_payload(decode=True) or b""
        return bruto.decode(msg.get_content_charset() or "utf-8", errors="ignore")
    except Exception:
        return ""


def _detalhes(msg):
    return {
        "remetente": _texto_cabecalho(msg["From"]),
        "assunto": _texto_cabecalho(msg["Subject"]),
        "corpo": _corpo_texto(msg),
    }


def _buscar_uid(mail, id_email):
    """Busca uma mensagem pelo UID e devolve o objeto de e-mail."""
    status, dados = mail.uid("FETCH", str(int(id_email)), "(RFC822)")
    if status != "OK" or not dados or not dados[0] or not isinstance(dados[0], tuple):
        raise RuntimeError(f"E-mail de UID {id_email} nao encontrado.")
    return email.message_from_bytes(dados[0][1])


def listar_emails(limite=10, filtro=None):
    """Lista e-mails da INBOX (somente leitura). O campo 'id' e o UID, nao a sequencia."""
    mail = _conectar()
    try:
        _abrir_caixa(mail)
        status, mensagens = mail.uid("SEARCH", None, "ALL")
        uids = mensagens[0].split() if mensagens and mensagens[0] else []
        selecionados = uids[-int(limite):] if limite else uids[-10:]
        resultado = []
        for uid in reversed(selecionados):
            status, dados = mail.uid("FETCH", uid, "(RFC822)")
            if status != "OK" or not dados or not isinstance(dados[0], tuple):
                continue
            info = _detalhes(email.message_from_bytes(dados[0][1]))
            if filtro:
                alvo = (info["assunto"] + " " + info["remetente"]).lower()
                if filtro.lower() not in alvo:
                    continue
            resultado.append({"id": int(uid), **info})
        return resultado
    finally:
        try:
            mail.logout()
        except Exception:
            pass


def ler_conteudo_email(id_email):
    """Retorna remetente, assunto e corpo completo de um e-mail, pelo UID."""
    mail = _conectar()
    try:
        _abrir_caixa(mail)
        info = _detalhes(_buscar_uid(mail, id_email))
        info["id"] = int(id_email)
        return info
    finally:
        try:
            mail.logout()
        except Exception:
            pass


def marcar_como_lido(id_email):
    """Marca o e-mail com o flag \\Seen (lido), identificado pelo UID."""
    mail = _conectar()
    try:
        _abrir_caixa(mail)
        status, _ = mail.uid("STORE", str(int(id_email)), "+FLAGS", "(\\Seen)")
        if status != "OK":
            raise RuntimeError(f"Nao consegui marcar o e-mail {id_email} como lido.")
        return f"E-mail {id_email} marcado como lido."
    finally:
        try:
            mail.logout()
        except Exception:
            pass


def excluir_email(id_email):
    """Move o e-mail (UID) para a lixeira do Gmail. Nunca apaga em definitivo."""
    mail = _conectar()
    try:
        _abrir_caixa(mail)
        status, _ = mail.uid("COPY", str(int(id_email)), PASTA_LIXEIRA)
        if status != "OK":
            raise RuntimeError(
                f"Nao consegui mover o e-mail {id_email} para a lixeira."
            )
        mail.uid("STORE", str(int(id_email)), "+FLAGS", "(\\Deleted)")
        mail.expunge()
        return f"E-mail {id_email} movido para a lixeira."
    finally:
        try:
            mail.logout()
        except Exception:
            pass


def enviar_email(destinatario, assunto, corpo):
    """Envia um e-mail via SMTP SSL do Gmail."""
    msg = MIMEText(corpo, "plain", "utf-8")
    msg["Subject"] = assunto
    msg["From"] = EMAIL
    msg["To"] = destinatario
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(EMAIL, SENHA_APP)
        server.send_message(msg)
    return f"E-mail enviado para {destinatario}."
