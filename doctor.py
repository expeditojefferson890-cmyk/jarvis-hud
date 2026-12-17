"""Diagnostico rapido do ambiente do J.A.R.V.I.S.

Uso:
    python doctor.py
    python doctor.py --rede   (tambem testa a conta do Gmail)

Nao exibe valores de credenciais: apenas se existem e se funcionam.
"""

import argparse
import importlib
import os
import shutil
import socket
import subprocess
import sys

FALHAS = []
AVISOS = []


def marcar(ok, texto, critico=True):
    if ok:
        print(f"[OK]    {texto}")
    elif critico:
        print(f"[FALHA] {texto}")
        FALHAS.append(texto)
    else:
        print(f"[AVISO] {texto}")
        AVISOS.append(texto)


def checar_python():
    versao = sys.version_info
    marcar(versao >= (3, 11), f"Python {versao.major}.{versao.minor} (minimo 3.11)")


def checar_pacotes():
    pacotes = {
        "flask": "Flask",
        "psutil": "psutil",
        "webview": "pywebview",
        "edge_tts": "edge-tts",
        "numpy": "numpy",
        "google.auth": "google-auth",
        "googleapiclient": "google-api-python-client",
    }
    for modulo, nome in pacotes.items():
        try:
            importlib.import_module(modulo)
            marcar(True, f"pacote {nome}")
        except Exception as erro:
            marcar(False, f"pacote {nome} ausente ({erro})")

    try:
        importlib.import_module("waitress")
        marcar(True, "pacote waitress")
    except Exception:
        marcar(False, "pacote waitress ausente; a HUD usara o servidor de desenvolvimento", critico=False)

    for modulo, nome in (("faster_whisper", "faster-whisper"), ("openwakeword", "openwakeword")):
        try:
            importlib.import_module(modulo)
            marcar(True, f"pacote {nome}")
        except Exception as erro:
            marcar(False, f"pacote {nome} ausente ({erro}); o ouvido nao funciona", critico=False)

    for modulo, nome in (("mediapipe", "mediapipe"), ("cv2", "opencv-contrib-python")):
        try:
            importlib.import_module(modulo)
            marcar(True, f"pacote {nome} (gestos globais)")
        except Exception as erro:
            marcar(
                False,
                f"pacote {nome} ausente ({erro}); gestos globais indisponiveis "
                "(pip install -r requirements-gestos.txt)",
                critico=False,
            )


def checar_ffmpeg():
    caminho = shutil.which("ffmpeg")
    marcar(bool(caminho), f"FFmpeg em {caminho or 'lugar nenhum'} (winget install Gyan.FFmpeg)")
    return caminho


def checar_credenciais():
    from jarvis import config

    pasta = os.path.join(config.PASTA_BASE, "meu_projeto_ia 02")
    credenciais = os.path.join(pasta, "credentials.json")
    token = os.path.join(pasta, "token.json")
    marcar(os.path.exists(credenciais), "credentials.json do Gmail")
    marcar(os.path.exists(token), "token.json do Gmail (rode autorizar_gmail.py se faltar)")

    chaves = {
        "GEMINI_API_KEY": "modelo principal Gemini",
        "GROQ_API_KEY": "modelo rapido Groq",
        "OPENROUTER_API_KEY": "reserva OpenRouter",
        "GMAIL_EMAIL": "conta do Gmail",
    }
    presentes = 0
    for nome, descricao in chaves.items():
        existe = bool(os.environ.get(nome))
        presentes += int(existe)
        marcar(existe, f"variavel {nome} ({descricao})", critico=False)
    marcar(
        bool(os.environ.get("GEMINI_API_KEY")),
        "chave principal do Gemini presente",
        critico=False,
    )
    marcar(presentes >= 3, "pelo menos tres variaveis de ambiente configuradas", critico=False)


def checar_porta():
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", 0))
            marcar(True, f"porta local livre (ex.: {s.getsockname()[1]})")
        except OSError as erro:
            marcar(False, f"nao consegui reservar porta local: {erro}")


def checar_microfone(ffmpeg):
    if not ffmpeg:
        marcar(False, "microfone nao testado: FFmpeg ausente", critico=False)
        return
    try:
        from jarvis.audio import encontrar_microfone_hud

        dispositivo = encontrar_microfone_hud(ffmpeg)
        marcar(bool(dispositivo), f"microfone {dispositivo or 'nao encontrado'}", critico=False)
    except Exception as erro:
        marcar(False, f"falha ao listar microfone: {erro}", critico=False)


def checar_gmail(rede):
    if not rede:
        print("[--]    conta do Gmail nao testada (use --rede)")
        return
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "meu_projeto_ia 02"))
        import gerenciador_emails as gerenciador

        perfil = gerenciador._servico().users().getProfile(userId="me").execute()
        total = perfil.get("messagesTotal")
        marcar(bool(perfil.get("emailAddress")), f"conta do Gmail autorizada ({total} mensagens)")
    except Exception as erro:
        marcar(False, f"conta do Gmail indisponivel: {erro}")


def checar_gestos():
    """Confirma que o modelo de maos e o WASM estao empacotados no projeto."""
    pasta = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "jarvis", "web", "gestos"
    )
    exigidos = (
        "gestos.js",
        "vision_bundle.mjs",
        "hand_landmarker.task",
        os.path.join("wasm", "vision_wasm_internal.js"),
        os.path.join("wasm", "vision_wasm_internal.wasm"),
    )
    faltando = [nome for nome in exigidos if not os.path.isfile(os.path.join(pasta, nome))]
    marcar(
        not faltando,
        "arquivos dos gestos"
        + ("" if not faltando else f" ausentes: {', '.join(faltando)}"),
        critico=False,
    )


def checar_camera():
    """Lista a webcam no Windows sem abrir o dispositivo."""
    if os.name != "nt":
        marcar(False, "camera nao verificada fora do Windows", critico=False)
        return
    try:
        resultado = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-PnpDevice -Class Camera -Status OK | "
                "Select-Object -First 1 -ExpandProperty FriendlyName",
            ],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        nome = (resultado.stdout or "").strip()
        marcar(bool(nome), f"camera {nome or 'nao encontrada'}", critico=False)
    except Exception as erro:
        marcar(False, f"falha ao listar camera: {erro}", critico=False)


def main():
    parser = argparse.ArgumentParser(description="Diagnostico do J.A.R.V.I.S.")
    parser.add_argument("--rede", action="store_true", help="testa a conta do Gmail")
    argumentos = parser.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

    print("J.A.R.V.I.S. // diagnostico\n")
    checar_python()
    checar_pacotes()
    ffmpeg = checar_ffmpeg()
    checar_credenciais()
    checar_porta()
    checar_microfone(ffmpeg)
    checar_camera()
    checar_gestos()
    checar_gmail(argumentos.rede)

    print()
    if FALHAS:
        print(f"Resultado: {len(FALHAS)} falha(s), {len(AVISOS)} aviso(s).")
        return 1
    print(f"Resultado: ambiente pronto, {len(AVISOS)} aviso(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
