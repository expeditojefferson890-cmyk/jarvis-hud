"""Autoriza o J.A.R.V.I.S. a acessar o Gmail do senhor (OAuth2).

Rodar uma unica vez, no terminal:
    python autorizar_gmail.py

O navegador abre, o senhor escolhe a conta e autoriza. O token fica em token.json.
Depois disso, o gerenciador renova o acesso sozinho.
"""

import os
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

import gerenciador_emails as gerenciador


def main():
    if not os.path.exists(gerenciador.ARQUIVO_CREDENCIAIS):
        print(
            "Nao encontrei credentials.json nesta pasta. Baixe o JSON do cliente "
            "OAuth (tipo 'Aplicativo para computador') no Google Cloud e salve aqui.",
            flush=True,
        )
        return 1

    print("Abrindo o navegador para a autorizacao do Gmail...", flush=True)
    fluxo = InstalledAppFlow.from_client_secrets_file(
        gerenciador.ARQUIVO_CREDENCIAIS, gerenciador.SCOPES
    )
    credenciais = fluxo.run_local_server(
        port=0,
        open_browser=True,
        access_type="offline",
        prompt="consent",
        authorization_prompt_message="Autorize o J.A.R.V.I.S. a acessar o Gmail.",
        success_message="Autorizado. Pode fechar esta aba e voltar ao terminal.",
    )
    with open(gerenciador.ARQUIVO_TOKEN, "w", encoding="utf-8") as destino:
        destino.write(credenciais.to_json())
    print(f"Token salvo em {gerenciador.ARQUIVO_TOKEN}", flush=True)

    try:
        perfil = gerenciador._servico().users().getProfile(userId="me").execute()
    except Exception as erro:
        print(f"Autenticou, mas a Gmail API recusou: {erro}", flush=True)
        return 1
    print(
        f"Conta autorizada: {perfil.get('emailAddress')} "
        f"({perfil.get('messagesTotal')} mensagens no total)",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
