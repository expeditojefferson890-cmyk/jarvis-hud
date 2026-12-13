import os

from config import carregar_env

carregar_env()

from litellm import completion

from gerenciador_emails import listar_emails


def buscar_ultimos_emails(quantidade=20):
    """Le os ultimos e-mails via OAuth (somente leitura) e formata para o prompt."""
    itens = listar_emails(quantidade)
    return "".join(
        f"- De: {item['remetente']} | Assunto: {item['assunto']}\n" for item in itens
    )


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
        messages=[{"role": "user", "content": prompt}],
    )
    print(f"\nIA: {resposta.choices[0].message.content}\n" + "-" * 40)
