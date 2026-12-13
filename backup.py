"""Backup seguro do projeto: leva o codigo e deixa os segredos de fora.

Uso:
    python backup.py
    python backup.py --destino "G:\\Meu Drive\\Jarvis"
    python backup.py --com-historico

O arquivo .zip gerado NAO contem .env, credentials.json, token.json, banco,
cache, logs, audio nem backups antigos. Guarde esses segredos num cofre ou
num pacote protegido por senha, separado do codigo.
"""

import argparse
import os
import sys
import zipfile
from datetime import datetime

PASTA_BASE = os.path.dirname(os.path.abspath(__file__))
PASTA_BACKUPS = os.path.join(PASTA_BASE, "backups")

ARQUIVOS_SECRETOS = {
    ".env",
    "credentials.json",
    "token.json",
    "memoria.db",
    "hud_cache.json",
}

PASTAS_IGNORADAS = {
    "__pycache__",
    ".ruff_cache",
    ".pytest_cache",
    "htmlcov",
    "hud_audio",
    "logs",
    "backups",
    "legado",
}

SUFIXOS_IGNORADOS = (
    ".pyc", ".pyo", ".log", ".key", ".pem", ".pfx", ".p12", ".jks", ".keystore",
)

LEIA_ME = """J.A.R.V.I.S. // backup seguro

Este pacote contem apenas codigo, documentacao e testes.
Ficaram de fora, de proposito:
  .env, credentials.json, token.json, memoria.db, hud_cache.json,
  logs, audio temporario, cache do Python e backups antigos.

Os segredos devem ser guardados separadamente, num gerenciador de senhas
ou num pacote protegido por senha. Nao os coloque neste .zip.
"""


def deve_excluir(relativo, com_historico=False):
    """Decide se um caminho relativo fica fora do backup."""
    partes = relativo.replace("\\", "/").split("/")
    nome = partes[-1]

    if nome in ARQUIVOS_SECRETOS or nome.startswith(".env."):
        return True
    if nome == ".coverage" or nome.startswith(".coverage."):
        return True
    if nome.endswith(SUFIXOS_IGNORADOS):
        return True
    if any(parte in PASTAS_IGNORADAS for parte in partes[:-1]):
        return True
    if not com_historico and partes[0] == ".git":
        return True
    return False


def criar_backup(destino=None, com_historico=False, raiz=PASTA_BASE):
    """Cria o .zip, confere a integridade e devolve o caminho e as estatisticas."""
    destino = destino or os.path.join(raiz, "backups")
    os.makedirs(destino, exist_ok=True)
    carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
    caminho_zip = os.path.join(destino, f"jarvis_backup_{carimbo}.zip")

    arquivos = 0
    total_bytes = 0
    with zipfile.ZipFile(caminho_zip, "w", zipfile.ZIP_DEFLATED) as pacote:
        for pasta, pastas, nomes in os.walk(raiz):
            pastas[:] = sorted(
                p for p in pastas
                if not deve_excluir(
                    os.path.relpath(os.path.join(pasta, p), raiz), com_historico
                ) and p not in PASTAS_IGNORADAS
            )
            for nome in sorted(nomes):
                absoluto = os.path.join(pasta, nome)
                relativo = os.path.relpath(absoluto, raiz)
                if os.path.abspath(absoluto) == os.path.abspath(caminho_zip):
                    continue
                if deve_excluir(relativo, com_historico):
                    continue
                pacote.write(absoluto, relativo.replace(os.sep, "/"))
                arquivos += 1
                total_bytes += os.path.getsize(absoluto)
        pacote.writestr("LEIA-ME_BACKUP.txt", LEIA_ME)

    with zipfile.ZipFile(caminho_zip) as pacote:
        if pacote.testzip() is not None:
            raise RuntimeError("O backup falhou na verificacao de integridade.")

    return caminho_zip, {"arquivos": arquivos, "bytes": total_bytes}


def main():
    parser = argparse.ArgumentParser(description="Backup seguro do J.A.R.V.I.S.")
    parser.add_argument(
        "--destino",
        default=None,
        help="pasta onde o .zip sera gravado (padrao: backups/ no projeto)",
    )
    parser.add_argument(
        "--com-historico",
        action="store_true",
        help="inclui a pasta .git (historico de commits)",
    )
    argumentos = parser.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

    caminho, estatisticas = criar_backup(argumentos.destino, argumentos.com_historico)
    tamanho = estatisticas["bytes"] / (1024 ** 2)
    print(f"Backup criado: {caminho}")
    print(f"Arquivos: {estatisticas['arquivos']} | Origem: {tamanho:.2f} MB")
    print("Segredos ficaram de fora. Guarde-os separadamente, em cofre ou pacote com senha.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
