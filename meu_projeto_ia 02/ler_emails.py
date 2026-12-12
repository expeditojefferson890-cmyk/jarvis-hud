import imaplib
import email
import os
from email.header import decode_header

from config import carregar_env

carregar_env()
EMAIL = os.environ["GMAIL_EMAIL"]
SENHA_APP = os.environ["GMAIL_APP_PASSWORD"]

mail = imaplib.IMAP4_SSL("imap.gmail.com")
mail.login(EMAIL, SENHA_APP)
mail.select("INBOX", readonly=True) # Modo SOMENTE LEITURA (nunca apaga nada)

status, mensagens = mail.search(None, "ALL")
ids = mensagens[0].split()[-10:] # Pega os ultimos 10 e-mails

print("\n=== ULTIMOS 10 E-MAILS ===\n")
for num in reversed(ids):
    _, dados = mail.fetch(num, "(RFC822)")
    msg = email.message_from_bytes(dados[0][1])
    assunto, enc = decode_header(msg["Subject"])[0]
    if isinstance(assunto, bytes):
        assunto = assunto.decode(enc or "utf-8", errors="ignore")
    print(f"De: {msg['From']}")
    print(f"Assunto: {assunto}\n" + "-"*40)

mail.logout()
