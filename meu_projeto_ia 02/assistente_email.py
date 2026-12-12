import imaplib
import email
import os
from email.header import decode_header

from config import carregar_env

carregar_env()

from litellm import completion

EMAIL = os.environ["GMAIL_EMAIL"]
SENHA_APP = os.environ["GMAIL_APP_PASSWORD"]

def buscar_ultimos_emails(quantidade=20):
    mail = imaplib.IMAP4_SSL("imap.gmail.com")
    mail.login(EMAIL, SENHA_APP)
    mail.select("INBOX", readonly=True) # Modo SOMENTE LEITURA (100% seguro)
    
    _, mensagens = mail.search(None, "ALL")
    ids = mensagens[0].split()[-quantidade:]
    
    lista_emails = ""
    for num in reversed(ids):
        _, dados = mail.fetch(num, "(RFC822)")
        msg = email.message_from_bytes(dados[0][1])
        assunto, enc = decode_header(msg["Subject"])[0]
        if isinstance(assunto, bytes):
            assunto = assunto.decode(enc or "utf-8", errors="ignore")
        lista_emails += f"- De: {msg['From']} | Assunto: {assunto}\n"
    
    mail.logout()
    return lista_emails

print("\n📥 Lendo seus últimos 20 e-mails com segurança...")
emails_recentes = buscar_ultimos_emails(20)
print("✅ E-mails carregados! Pode perguntar o que quiser (digite 'sair' para fechar).\n")

while True:
    pergunta = input("Você: ")
    if pergunta.lower() in ["sair", "exit"]:
        break
        
    prompt = f"""
    Você é meu assistente pessoal. Responda em português de forma curta e direta.
    Aqui estão os meus últimos e-mails recebidos:
    {emails_recentes}
    
    Meu pedido: {pergunta}
    """
    
    resposta = completion(
        model="openrouter/openrouter/free",
        messages=[{"role": "user", "content": prompt}]
    )
    print(f"\nIA: {resposta.choices[0].message.content}\n" + "-"*40)
