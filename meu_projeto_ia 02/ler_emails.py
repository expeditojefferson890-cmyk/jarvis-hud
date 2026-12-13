"""Lista os ultimos 10 e-mails da caixa de entrada (somente leitura), via OAuth.

Uso: python ler_emails.py
"""

from gerenciador_emails import listar_emails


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
