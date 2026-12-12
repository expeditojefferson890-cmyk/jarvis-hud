"""Jarvis — assistente de voz direto no terminal para este projeto.

Captura o microfone com sounddevice no dispositivo que funcionou nesta maquina
(WDM-KS "Grupo de microfones Realtek HD Audio Mic Array input", indice 10,
48000 Hz, 2 canais), converte para 16 kHz mono em memoria e entrega ao
SpeechRecognition. Envia o comando ao OpenCode com `opencode run` nesta pasta
e fala a resposta com edge-tts em segundo plano, sem abrir janelas.

Dependencias:
    pip install sounddevice scipy numpy SpeechRecognition edge-tts pygame

Uso:
    python jarvis.py                      # modo voz: diga "Jarvis" e o comando
    python jarvis.py "faca um resumo"     # atalho: manda o texto direto
"""

import asyncio
import io
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path

import numpy as np
import sounddevice as sd
from scipy.io import wavfile
from scipy.signal import resample_poly

try:
    import edge_tts
    import speech_recognition as sr

    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    import pygame
except ImportError as exc:
    raise SystemExit(
        f"Dependência faltando: {exc}\n"
        "Instale com: pip install sounddevice scipy numpy "
        "SpeechRecognition edge-tts pygame"
    ) from exc

# --- Configurações -----------------------------------------------------------
PROJECT_DIR = Path(__file__).resolve().parent
VOZ = "pt-BR-AntonioNeural"
IDIOMA = "pt-BR"
PALAVRA_CHAVE = "jarvis"
DISPOSITIVO = 10        # WDM-KS: Grupo de microfones (Realtek HD Audio Mic Array input)
TAXA_CAPTURA = 48000    # Hz, taxa que abriu e captou audio real nesta maquina
CANAIS_CAPTURA = 2
TAXA_RECONHECIMENTO = 16000
LIMITE_GRAVACAO = 10
ESPERA_FALA = 8
SILENCIO_FINAL = 0.8
COMANDOS_DE_SAIDA = {
    "sair", "parar", "encerrar", "desligar", "exit", "stop",
    "sair do programa", "encerrar o jarvis",
}


def normalizar(texto: str) -> str:
    """Remove acentos e deixa em minúsculas para comparar a palavra-chave."""
    sem_acento = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in sem_acento if unicodedata.category(c) != "Mn")


# --- Fala em segundo plano ---------------------------------------------------
_fila_de_fala: queue.Queue[str] = queue.Queue()
_worker_iniciado = False
_trava_worker = threading.Lock()


def _tocar_audio(caminho: Path) -> None:
    """Toca o mp3 com pygame.mixer: apenas áudio, nenhuma janela na tela."""
    if not pygame.mixer.get_init():
        pygame.mixer.init()
    pygame.mixer.music.load(str(caminho))
    try:
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            time.sleep(0.1)
    finally:
        pygame.mixer.music.unload()


def _worker_fala() -> None:
    """Consome a fila e fala uma resposta de cada vez, sem bloquear o loop."""
    while True:
        texto = _fila_de_fala.get()
        try:
            destino = Path(tempfile.gettempdir()) / "jarvis_resposta.mp3"
            asyncio.run(edge_tts.Communicate(texto, VOZ, rate="+5%").save(destino))
            _tocar_audio(destino)
        except Exception as exc:
            print(f"[Jarvis] Não consegui falar: {exc}")
        finally:
            _fila_de_fala.task_done()


def falar(texto: str) -> None:
    """Enfileira o texto para ser falado em segundo plano pelo worker."""
    global _worker_iniciado
    texto = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", texto).strip()
    if not texto:
        return
    with _trava_worker:
        if not _worker_iniciado:
            threading.Thread(target=_worker_fala, daemon=True).start()
            _worker_iniciado = True
    _fila_de_fala.put(texto)


def aguardar_fala() -> None:
    """Espera o worker terminar de falar antes de encerrar o programa."""
    if _worker_iniciado:
        _fila_de_fala.join()


# --- Captura de audio ---------------------------------------------------------
def gravar_audio() -> io.BytesIO | None:
    """Grava fala com sounddevice e devolve WAV de 16 kHz mono em memoria."""
    blocos = []
    ruidos = []
    iniciado = False
    ultima_fala = None
    inicio = time.monotonic()
    parar = threading.Event()

    def callback(indata, frames, quando, status):
        nonlocal iniciado, ultima_fala
        if status:
            print(f"[Jarvis] aviso de audio: {status}")
        bloco = np.array(indata, copy=True)
        blocos.append(bloco)
        rms = float(np.sqrt(np.mean(bloco.astype(np.float64) ** 2)))
        agora = time.monotonic()

        if len(ruidos) < 3:
            ruidos.append(rms)
            return

        fundo = max(sum(ruidos) / len(ruidos), 1.0)
        limiar = max(fundo * 3, 50.0)

        if not iniciado:
            if rms > limiar:
                iniciado = True
                ultima_fala = agora
            elif agora - inicio > ESPERA_FALA:
                parar.set()
            return

        if rms > limiar * 0.7:
            ultima_fala = agora
        elif ultima_fala and agora - ultima_fala > SILENCIO_FINAL:
            parar.set()
        if agora - inicio > LIMITE_GRAVACAO:
            parar.set()

    try:
        with sd.InputStream(
            device=DISPOSITIVO,
            samplerate=TAXA_CAPTURA,
            channels=CANAIS_CAPTURA,
            dtype="int16",
            callback=callback,
        ):
            parar.wait(LIMITE_GRAVACAO + 1)
    except Exception as exc:
        print(f"[Jarvis] Não consegui abrir o microfone: {exc}")
        return None

    if not iniciado or not blocos:
        return None

    dados = np.concatenate(blocos)
    mono = dados.mean(axis=1) if dados.ndim > 1 and dados.shape[1] > 1 else dados.ravel()
    if TAXA_CAPTURA != TAXA_RECONHECIMENTO:
        mono = resample_poly(mono, TAXA_RECONHECIMENTO, TAXA_CAPTURA)
    pico = float(np.max(np.abs(mono))) if mono.size else 0.0
    if pico > 0:
        mono = mono * min(8000.0 / pico, 8.0)
    mono = np.clip(np.rint(mono), -32768, 32767)

    wav = io.BytesIO()
    wavfile.write(wav, TAXA_RECONHECIMENTO, mono.astype(np.int16).reshape(-1, 1))
    wav.seek(0)
    return wav


def ouvir(
    aviso: str | None = None, timeout: int | None = None, limite: int = 10
) -> str | None:
    """Ouve o microfone e devolve o texto reconhecido (ou None se falhar)."""
    if aviso:
        print(f"[Jarvis] {aviso}")
    wav = gravar_audio()
    if wav is None:
        return None
    with sr.AudioFile(wav) as fonte:
        audio = reconhecedor.record(fonte)
    try:
        return reconhecedor.recognize_google(audio, language=IDIOMA)
    except sr.UnknownValueError:
        return None
    except sr.RequestError as exc:
        print(f"[Jarvis] Serviço de reconhecimento indisponível: {exc}")
        return None


reconhecedor = sr.Recognizer()


# --- Comandos ----------------------------------------------------------------
def extrair_comando(frase: str) -> str | None:
    """Se a frase contiver 'Jarvis', devolve o que vem depois da palavra-chave."""
    posicao = normalizar(frase).find(PALAVRA_CHAVE)
    if posicao == -1:
        return None
    return frase[posicao + len(PALAVRA_CHAVE):].strip(" ,.!?:;-")


def quer_sair(comando: str) -> bool:
    return normalizar(comando).strip(" .!?") in COMANDOS_DE_SAIDA


def localizar_opencode() -> str | None:
    for nome in ("opencode", "opencode.cmd", "opencode.exe"):
        caminho = shutil.which(nome)
        if caminho:
            return caminho
    return None


def resumir(saida: str) -> str:
    """Limpa ANSI/markdown para a fala, sem cortar a resposta."""
    limpo = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", " ", saida)
    limpo = re.sub(r"[`*_#>]", " ", limpo)
    limpo = " ".join(limpo.split())
    return limpo or "Pronto, senhor."


def executar_comando(comando: str) -> None:
    """Envia o comando ao OpenCode na pasta do projeto e fala um resumo."""
    executavel = localizar_opencode()
    if not executavel:
        print("[Jarvis] 'opencode' não encontrado no PATH.", file=sys.stderr)
        falar("Não encontrei o OpenCode, senhor.")
        return

    print(f"[Jarvis] Enviando ao OpenCode: {comando}")
    falar("Processando, senhor.")
    try:
        resultado = subprocess.run(
            [executavel, "run", comando],
            cwd=str(PROJECT_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except subprocess.TimeoutExpired:
        falar("O OpenCode demorou demais, senhor. Interrompi a espera.")
        return

    if resultado.returncode != 0:
        print((resultado.stdout or "").strip())
        print(f"[OpenCode] {(resultado.stderr or '').strip()}", file=sys.stderr)
        falar("O OpenCode encontrou um erro. Os detalhes estão no terminal.")
        return

    saida = (resultado.stdout or "").strip()
    print(saida or "(sem saída do OpenCode)")
    falar(resumir(saida))


def main() -> None:
    if len(sys.argv) > 1:
        executar_comando(" ".join(sys.argv[1:]))
        aguardar_fala()
        return

    if not localizar_opencode():
        raise SystemExit("'opencode' não encontrado no PATH. Instale-o antes de usar.")

    print("=" * 50)
    print(" Jarvis online — diga 'Jarvis' e depois o comando.")
    print(" Diga 'sair' para encerrar. Ctrl+C também funciona.")
    print("=" * 50)
    falar("Jarvis online, senhor. Diga Jarvis para me chamar.")

    try:
        while True:
            frase = ouvir(limite=8)
            if not frase:
                continue

            print(f"[Ouvido] {frase}")
            comando = extrair_comando(frase)
            if comando is None:
                continue

            falar("Sim, senhor.")
            if not comando:
                continue

            if quer_sair(comando):
                falar("Encerrando, senhor. Até logo.")
                break

            executar_comando(comando)
    except KeyboardInterrupt:
        falar("Até logo, senhor.")
    finally:
        aguardar_fala()


if __name__ == "__main__":
    main()
