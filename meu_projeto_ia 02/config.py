"""Carrega as credenciais do arquivo .env sem dependências extras."""

import os
from pathlib import Path

CAMINHO_ENV = Path(__file__).resolve().parent / ".env"


def carregar_env() -> None:
    """Lê .env e exporta as variáveis (valores reais do ambiente têm prioridade)."""
    if not CAMINHO_ENV.exists():
        raise SystemExit(
            f"Arquivo {CAMINHO_ENV.name} não encontrado. Crie-o com "
            "GMAIL_EMAIL, GMAIL_APP_PASSWORD e OPENROUTER_API_KEY."
        )

    for linha in CAMINHO_ENV.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        os.environ.setdefault(chave.strip(), valor.strip().strip('"').strip("'"))
