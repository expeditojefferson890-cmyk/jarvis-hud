"""JARVIS — assistente de voz direto no terminal, sem navegador.

Captura o microfone com sounddevice no dispositivo que funcionou nesta maquina
(WDM-KS "Grupo de microfones Realtek HD Audio Mic Array input", indice 10,
48000 Hz, 2 canais), converte para 16 kHz mono em memoria e entrega ao
SpeechRecognition. As respostas vao ao OpenCode (`opencode run`) e sao faladas
com edge-tts via pygame.

Dependencias:
    pip install sounddevice scipy numpy SpeechRecognition edge-tts pygame

Uso:
    python jarvis.py                       # modo voz: diga "Jarvis" e o comando
    python jarvis.py "faca um resumo"      # atalho por texto, sem microfone
"""

import asyncio
import io
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata

import numpy as np
import sounddevice as sd
from scipy.io import wavfile
from scipy.signal import resample_poly

import edge_tts
import pygame
import speech_recognition as sr

# --- Configuracoes -----------------------------------------------------------
VOZ = "pt-BR-AntonioNeural"
PITCH = "-2Hz"
RATE = "+5%"
IDIOMA = "pt-BR"
PALAVRA_CHAVE = "jarvis"
DISPOSITIVO = 10        # WDM-KS: Grupo de microfones (Realtek HD Audio Mic Array input)
TAXA_CAPTURA = 48000    # Hz, taxa que abriu e captou audio real nesta maquina
CANAIS_CAPTURA = 2
TAXA_RECONHECIMENTO = 16000
LIMITE_GRAVACAO = 10    # segundos maximos por frase
ESPERA_FALA = 8         # segundos esperando alguem comecar a falar
SILENCIO_FINAL = 0.8    # segundos de silencio para encerrar

COMANDOS_DE_SAIDA = {
    "sair", "parar", "encerrar", "desligar", "exit", "stop",
    "sair do programa", "encerrar o jarvis",
}

trava_fala = threading.Lock()


def normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in sem_acento if unicodedata.category(c) != "Mn")


def extrair_comando(frase: str) -> str | None:
    posicao = normalizar(frase).find(PALAVRA_CHAVE)
    if posicao == -1:
        return None
    return frase[posicao + len(PALAVRA_CHAVE):].strip(" ,.!?:;-")


def quer_sair(comando: str) -> bool:
    return normalizar(comando).strip(" .!?") in COMANDOS_DE_SAIDA


def falar(texto: str) -> None:
    """Fala com edge-tts puro e pygame (sem abrir janelas)."""
    texto = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", texto).strip()
    if not texto:
        return
    with trava_fala:
        print(f"\nJarvis: {texto}")
        arquivo_mp3 = "resposta.mp3"

        async def gerar_audio():
            communicate = edge_tts.Communicate(texto, VOZ, pitch=PITCH, rate=RATE)
            await communicate.save(arquivo_mp3)

        try:
            asyncio.run(gerar_audio())
            pygame.mixer.init()
            pygame.mixer.music.load(arquivo_mp3)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                time.sleep(0.1)
            pygame.mixer.quit()
        finally:
            if os.path.exists(arquivo_mp3):
                os.remove(arquivo_mp3)


def resumir(saida: str) -> str:
    """Limpa ANSI/markdown e corta o texto para a fala."""
    limpo = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", " ", saida)
    limpo = re.sub(r"[`*_#>]", " ", limpo)
    limpo = " ".join(limpo.split())
    if not limpo:
        return "Pronto, senhor."
    return limpo


def perguntar_ao_opencode(prompt: str) -> str:
    """Envia o comando ao OpenCode na pasta atual e devolve a saida."""
    print("Processando no OpenCode...")
    try:
        resultado = subprocess.run(
            ["opencode", "run", prompt],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except Exception as exc:
        return f"Desculpe, senhor, ocorreu um erro ao acessar o núcleo: {exc}"
    if resultado.returncode != 0:
        print((resultado.stderr or "").strip())
        return "O OpenCode encontrou um erro. Os detalhes estão no terminal."
    return (resultado.stdout or "").strip() or "Tarefa concluída, senhor."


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
        print(f"[Jarvis] Nao consegui abrir o microfone: {exc}")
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


def ouvir() -> str:
    print("\nOuvindo...")
    wav = gravar_audio()
    if wav is None:
        return ""
    reconhecedor = sr.Recognizer()
    with sr.AudioFile(wav) as fonte:
        audio = reconhecedor.record(fonte)
    try:
        comando = reconhecedor.recognize_google(audio, language=IDIOMA)
        print(f"Você: {comando}")
        return comando.lower()
    except sr.UnknownValueError:
        return ""
    except sr.RequestError as exc:
        print(f"Erro no reconhecimento: {exc}")
        return ""


def main() -> None:
    if len(sys.argv) > 1:
        resposta = perguntar_ao_opencode(" ".join(sys.argv[1:]))
        print(resposta)
        falar(resumir(resposta))
        return

    print("=" * 50)
    print(" JARVIS online — diga 'Jarvis' e depois o comando.")
    print(" Diga 'sair' para encerrar. Ctrl+C também funciona.")
    print("=" * 50)
    falar("Jarvis online, senhor. Diga Jarvis para me chamar.")

    try:
        while True:
            frase = ouvir()
            if not frase:
                continue
            comando = extrair_comando(frase)
            if comando is None:
                continue
            falar("Sim, senhor.")
            if not comando:
                continue
            if quer_sair(comando):
                falar("Encerrando, senhor. Até logo.")
                break
            resposta = perguntar_ao_opencode(comando)
            print(resposta)
            falar(resumir(resposta))
    except KeyboardInterrupt:
        falar("Até logo, senhor.")


if __name__ == "__main__":
    main()
