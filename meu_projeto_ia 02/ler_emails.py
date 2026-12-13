"""Lista os ultimos 10 e-mails da caixa de entrada (somente leitura), via OAuth.

Uso: python ler_emails.py
"""

import sys

from gerenciador_emails import listar_emails

# O console do Windows usa cp1252 e engasga com emoji em assunto de e-mail.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except AttributeError:
    pass


def main():
    try:
        emails = listar_emails(10)
    except Exception as erro:
        print(f"Falha ao listar e-mails: {erro}")
        return
    print("\n=== ULTIMOS 10 E-MAILS ===\n")
    for item in emails:
        print(f"De: {item['remetente']}")
        print(f"Assunto: {item['assunto']}\n" + "-" * 40)


if __name__ == "__main__":
    main()
