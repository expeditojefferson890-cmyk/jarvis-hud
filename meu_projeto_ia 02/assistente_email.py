"""Conversa no terminal sobre os ultimos e-mails, usando a OpenRouter direto.

Uso:
    python assistente_email.py

Le os ultimos 20 e-mails via OAuth (somente leitura) e abre um bate-papo.
Digitar "sair" ou "exit" encerra.
"""

import json
import os
import urllib.request

from config import carregar_env

carregar_env()

from gerenciador_emails import listar_emails  # noqa: E402

URL_OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
MODELO = os.environ.get("OPENROUTER_MODEL", "openrouter/free")


def buscar_ultimos_emails(quantidade=20):
    """Le os ultimos e-mails via OAuth (somente leitura) e formata para o prompt."""
    itens = listar_emails(quantidade)
    return "".join(
        f"- De: {item['remetente']} | Assunto: {item['assunto']}\n" for item in itens
    )


def perguntar(prompt):
    """Chama a OpenRouter sem dependencia extra; devolve texto legivel em caso de falha."""
    chave = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not chave:
        return "A variavel OPENROUTER_API_KEY nao esta configurada no .env."
    pedido = urllib.request.Request(
        URL_OPENROUTER,
        data=json.dumps({
            "model": MODELO,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.5,
            "max_tokens": 400,
        }).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {chave}",
            "Content-Type": "application/json",
            "User-Agent": "JARVIS-EMAIL/1.0",
        },
    )
    try:
        with urllib.request.urlopen(pedido, timeout=40) as resposta:
            dados = json.loads(resposta.read().decode("utf-8"))
        return (dados["choices"][0]["message"].get("content") or "").strip()
    except Exception as erro:
        return f"Falha ao falar com a OpenRouter: {erro}"


def main():
    print("\nLendo seus ultimos 20 e-mails com seguranca...")
    emails_recentes = buscar_ultimos_emails(20)
    print("E-mails carregados! Pode perguntar o que quiser (digite 'sair' para fechar).\n")

    while True:
        pergunta = input("Voce: ")
        if pergunta.lower() in ["sair", "exit"]:
            break

        prompt = f"""
        Voce e meu assistente pessoal. Responda em portugues de forma curta e direta.
        Aqui estao os meus ultimos e-mails recebidos:
        {emails_recentes}

        Meu pedido: {pergunta}
        """
        print(f"\nIA: {perguntar(prompt)}\n" + "-" * 40)


if __name__ == "__main__":
    main()
