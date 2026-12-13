import asyncio
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import uuid
from collections import deque
from datetime import datetime

import edge_tts
import numpy as np
import pygame
from faster_whisper import WhisperModel
from openwakeword.model import Model

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# Pasta base do projeto (para funcionar de qualquer lugar)
PASTA_BASE = os.path.dirname(os.path.abspath(__file__))
VOZ = "pt-BR-AntonioNeural"  # voz masculina brasileira, edge-tts puro
PITCH = "-2Hz"               # ajuste mínimo, sem distorção
RATE = "+5%"

PROMPT_PT = "Jarvis, e-mails, arquivos, abrir, pesquisar, computador, Senhor."
VOZ_LOCAL = "Microsoft Maria Desktop"
DLL_SPEECH = (
    r"C:\Windows\Microsoft.NET\assembly\GAC_MSIL\System.Speech"
    r"\v4.0_4.0.0.0__31bf3856ad364e35\System.Speech.dll"
)


def normalizar(texto):
    sem_acento = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in sem_acento if unicodedata.category(c) != "Mn")


def resposta_local(texto):
    """Respostas instantâneas, sem modelo nem rede."""
    t = normalizar(texto).strip().strip("?!. ")
    if t.startswith("quanto e "):
        t = t[len("quanto e "):].strip()
    agora = datetime.now()
    if t in ("oi", "ola", "bom dia", "boa tarde", "boa noite", "e ai"):
        return "Olá, senhor. Pronto para ajudar."
    if t in ("como vai", "tudo bem", "como esta"):
        return "Estou bem, senhor. À sua disposição."
    if t in ("obrigado", "obrigada", "valeu"):
        return "À disposição, senhor."
    if t in ("que horas sao", "horas sao", "que hora e"):
        return f"São {agora.hour} horas e {agora.minute} minutos, senhor."
    if t in ("que dia", "data de hoje", "hoje e dia"):
        meses = ("janeiro", "fevereiro", "março", "abril", "maio", "junho",
                 "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
        return f"Hoje é dia {agora.day} de {meses[agora.month - 1]} de {agora.year}, senhor."
    conta = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*([+\-*/x])\s*(\d+(?:[.,]\d+)?)", t)
    if conta:
        a = float(conta.group(1).replace(",", "."))
        b = float(conta.group(3).replace(",", "."))
        op = conta.group(2)
        if op == "+":
            valor = a + b
        elif op == "-":
            valor = a - b
        elif op in ("*", "x"):
            valor = a * b
        elif b != 0:
            valor = a / b
        else:
            return "Divisão por zero não dá, senhor."
        if valor == int(valor):
            valor = int(valor)
        return f"É {valor}, senhor."
    return None


def aquecer_voz_local():
    """Inicializa o CLR na subida para a primeira resposta não pagar essa taxa."""
    try:
        import clr

        clr.AddReference(DLL_SPEECH)
        from System.Speech.Synthesis import SpeechSynthesizer

        sintetizador = SpeechSynthesizer()
        sintetizador.SelectVoice(VOZ_LOCAL)
        sintetizador.Rate = 1
        temporario = os.path.join(PASTA_BASE, "aquecimento_voz.wav")
        sintetizador.SetOutputToWaveFile(temporario)
        sintetizador.Speak(" ")
        sintetizador.Dispose()
        if os.path.exists(temporario):
            os.remove(temporario)
    except Exception:
        pass


def falar_local(texto):
    """Voz Windows offline: fala quase na hora, sem chamada de rede."""
    global _mixer_pronto
    try:
        if not os.path.exists(DLL_SPEECH):
            return False
        import clr

        clr.AddReference(DLL_SPEECH)
        from System.Speech.Synthesis import SpeechSynthesizer

        sintetizador = SpeechSynthesizer()
        sintetizador.SelectVoice(VOZ_LOCAL)
        sintetizador.Rate = 1
        sintetizador.SetOutputToDefaultAudioDevice()
        sintetizador.Speak(texto)  # fala direto, sem gerar arquivo nem pygame
        sintetizador.Dispose()
        return True
    except Exception as erro:
        print(f"[SAPI] {erro}")
        return False

_mixer_pronto = False
ultima_fala = [0.0]
conversa_ate = [0.0]  # janela de diálogo contínuo após falar
falando = threading.Event()
interromper = threading.Event()  # barge-in: usuário falou durante a resposta
inicio_fala = [0.0]  # marca quando a resposta começou a tocar

# 1. FUNÇÃO DE FALA (BOCA DO JARVIS) — edge-tts puro, sem efeitos


def falar(texto):
    """Fala em thread separada: o microfone continua ouvindo para barge-in."""
    global _mixer_pronto
    ultima_fala[0] = time.time()
    if falando.is_set():
        interromper.set()
        time.sleep(0.2)
    interromper.clear()
    falando.set()
    print(f"\nJarvis: {texto}")
    arquivo_mp3 = os.path.join(PASTA_BASE, f"resposta_voz_{uuid.uuid4().hex}.mp3")

    async def gerar():
        communicate = edge_tts.Communicate(texto, VOZ, pitch=PITCH, rate=RATE)
        await communicate.save(arquivo_mp3)

    try:
        asyncio.run(gerar())
    except Exception as erro:
        print(f"[TTS] {erro}")
        falando.clear()
        return

    def tocar():
        global _mixer_pronto
        try:
            if not _mixer_pronto:
                pygame.mixer.init()
                _mixer_pronto = True
            pygame.mixer.music.set_volume(1.0)
            pygame.mixer.music.load(arquivo_mp3)
            pygame.mixer.music.play()
            inicio_fala[0] = time.time()
            while pygame.mixer.music.get_busy():
                if interromper.is_set():
                    pygame.mixer.music.stop()
                    print("\n[!] Interrompido pelo senhor.")
                    break
                time.sleep(0.05)
            ultima_fala[0] = time.time()
            conversa_ate[0] = time.time() + 15.0  # escuta ativa para diálogo contínuo
            pygame.mixer.music.unload()
        finally:
            falando.clear()
            interromper.clear()
            if os.path.exists(arquivo_mp3):
                try:
                    os.remove(arquivo_mp3)
                except PermissionError:
                    pass

    threading.Thread(target=tocar, daemon=True).start()

# 2. CAPTURA DE ÁUDIO VIA FFMPEG (DIRECTSHOW)
def encontrar_ffmpeg():
    caminho = shutil.which("ffmpeg")
    if caminho:
        return caminho
    local = os.environ.get("LOCALAPPDATA", "")
    base = os.path.join(local, "Microsoft", "WinGet", "Packages")
    if os.path.isdir(base):
        for raiz, _, arquivos in os.walk(base):
            if "ffmpeg.exe" in arquivos:
                return os.path.join(raiz, "ffmpeg.exe")
    raise RuntimeError("FFmpeg não encontrado no PATH nem na pasta do WinGet, Senhor.")


def encontrar_dispositivo_audio(ffmpeg):
    resultado = subprocess.run(
        [ffmpeg, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30
    )
    texto = (resultado.stderr or "") + "\n" + (resultado.stdout or "")
    nomes = re.findall(r'"([^"]+)"\s*\(audio\)', texto)
    if not nomes:
        raise RuntimeError("O FFmpeg não listou dispositivos de áudio, Senhor.")

    print("[FFmpeg] Dispositivos de áudio encontrados:")
    for nome in nomes:
        print(f"   - {nome}")

    bloqueados = ("alto-falante", "speaker", "output", "headphone", "saída", "saida")

    def pontuar(nome):
        n = nome.lower()
        pontos = 0
        if "grupo de microfones" in n or "microphone array" in n:
            pontos += 100
        if "realtek" in n:
            pontos += 50
        if "realtek(r) audio" in n:
            pontos += 60
        if any(t in n for t in bloqueados):
            pontos -= 200
        return pontos

    melhor = max(nomes, key=pontuar)
    if pontuar(melhor) <= 0:
        raise RuntimeError("Nenhum microfone Realtek encontrado na listagem do FFmpeg, Senhor.")
    print(f"[OK] Captura via FFmpeg: '{melhor}' -> 16000 Hz mono")
    return melhor


def ler_bloco(stream, tamanho):
    dados = bytearray()
    while len(dados) < tamanho:
        parte = stream.read(tamanho - len(dados))
        if not parte:
            raise EOFError("O FFmpeg encerrou o fluxo de áudio, Senhor.")
        dados.extend(parte)
    return bytes(dados)


def rms_de(audio):
    return float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))


def normalizar_pico(audio):
    """Normaliza o pico suavemente sem estourar o sinal."""
    pico = float(np.max(np.abs(audio.astype(np.int32))))
    if pico == 0:
        return audio
    fator = min(30000.0 / pico, 3.0)
    return np.clip(audio.astype(np.float32) * fator, -32768, 32767).astype(np.int16)


def normalizar_float(audio):
    pico = float(np.max(np.abs(audio)))
    if pico < 0.01:
        return audio
    fator = min(0.9 / pico, 3.0)
    return np.clip(audio * fator, -1.0, 1.0)


def gravar_ate_silencio(processo, pre_buffer, tamanho_bloco, taxa):
    """Grava a partir do pré-buffer até 1,5 s de silêncio (máx. 25 s)."""
    pedacos = list(pre_buffer)
    silencio = 0.0
    inicio = time.time()
    duracao_bloco = 1280 / taxa  # 0,08 s
    ruido = np.median([rms_de(p) for p in list(pre_buffer)[:6]]) if len(pre_buffer) >= 6 else 0.0
    limite_silencio = max(250.0, ruido * 2.0)

    while time.time() - inicio < 25.0:
        bloco = ler_bloco(processo.stdout, tamanho_bloco)
        audio = np.frombuffer(bloco, dtype="<i2").astype(np.int16)
        pedacos.append(audio.copy())
        if rms_de(audio) < limite_silencio:
            silencio += duracao_bloco
        else:
            silencio = 0.0
        if silencio >= 1.5:
            break

    frames = np.concatenate(pedacos)
    tempo = round(len(frames) / taxa, 1)
    print(f"[Gravação] {tempo} s capturados")
    return normalizar_float(frames.astype(np.float32) / 32768.0)


# 3. CÉREBRO (ENVIA PARA O OPENCODE)
def limpar_texto(texto):
    limpo = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", " ", texto)
    limpo = re.sub(r"[`*_#>]", " ", limpo)
    return " ".join(limpo.split())


def chamar_opencode(comando):
    texto = comando.lower()
    if "que horas" in texto or "hora atual" in texto:
        return f"São {datetime.now().strftime('%H:%M')}, Senhor."
    if "que dia" in texto or "data de hoje" in texto:
        return f"Hoje é {datetime.now().strftime('%d/%m/%Y')}, Senhor."

    print(f"Enviando para o OpenCode: {comando}")
    executavel = None
    for nome in ("opencode", "opencode.cmd", "opencode.exe"):
        executavel = shutil.which(nome)
        if executavel:
            break
    if not executavel:
        return "Não encontrei o OpenCode no PATH, Senhor."
    try:
        resultado = subprocess.run(
            [executavel, "run", "-s", "ses_voz_chat", comando],
            cwd=PASTA_BASE,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        )
    except subprocess.TimeoutExpired:
        return "O OpenCode demorou demais e foi interrompido, Senhor."
    except Exception as e:
        return f"Erro ao acessar o OpenCode: {e}"

    if resultado.returncode != 0:
        erro = limpar_texto(resultado.stderr)
        if "limit" in erro.lower() or "key" in erro.lower():
            return "A chave da OpenRouter atingiu o limite, Senhor. Atualize a chave para eu voltar a responder."
        return f"O OpenCode falhou: {erro[:180]}" if erro else "O OpenCode falhou sem informar o motivo, Senhor."

    resposta = limpar_texto(resultado.stdout)
    if not resposta:
        return "Não obtive resposta do OpenCode, Senhor."
    return resposta

# 4. LOOP PRINCIPAL (OUVIDO + TRANSCRIÇÃO)
if __name__ == "__main__":
    print("Iniciando sistemas de voz...")
    ffmpeg = encontrar_ffmpeg()
    dispositivo = encontrar_dispositivo_audio(ffmpeg)

    print("Carregando modelos locais (openWakeWord e Whisper)...")
    # LIMIAR_WAKW = 0.30 conforme pedido; VAD filtra ruído de fundo.
    oww = Model(
        wakeword_models=["hey_jarvis"],
        inference_framework="onnx",
        vad_threshold=0.5,
    )
    LIMIAR_WAKE = 0.15
    whisper = WhisperModel("tiny", device="cpu", compute_type="int8")
    detector_model = WhisperModel("tiny", device="cpu", compute_type="int8")

    aquecer_voz_local()
    falar("Sistemas locais online. Diga Jarvis para me chamar, Senhor.")

    TAMANHO_BLOCO = 2560  # 1280 amostras int16 = 80 ms a 16000 Hz
    TAXA = 16000
    PRE_BUFFER = 13  # ~1,0 s antes da palavra-chave

    buffer_recente = deque(maxlen=PRE_BUFFER)
    buffer_detect = deque(maxlen=40)
    lock_detect = threading.Lock()
    ativacao = threading.Event()
    parar = threading.Event()
    ultimo_texto = [""]
    frames_voz = [0]  # fala contínua detectada na janela de diálogo
    frames_interrupcao = [0]  # barge-in durante a resposta
    LIMIAR_INTERROMPER = 6000.0

    # Detector auxiliar: reconhece a palavra exata "Jarvis" em português.
    def detector():
        while not parar.is_set():
            time.sleep(0.5)
            if falando.is_set() or time.time() - ultima_fala[0] < 2.0:
                continue
            with lock_detect:
                pedacos = list(buffer_detect)
            if len(pedacos) < 8:
                continue
            audio = np.concatenate(pedacos).astype(np.float32) / 32768.0
            if len(audio) > 24000:
                audio = audio[-24000:]
            try:
                segmentos, _ = detector_model.transcribe(
                    audio, language="pt",
                    initial_prompt="Jarvis",
                    condition_on_previous_text=False,
                    no_speech_threshold=0.6,
                )
                texto = " ".join(s.text for s in segmentos).lower().strip()
            except Exception:
                continue
            ultimo_texto[0] = texto
            with lock_detect:
                buffer_detect.clear()
            pico = max(float(np.max(np.abs(p))) / 32768.0 for p in pedacos)
            if "jarvis" in texto and pico > 0.15:
                ativacao.set()

    thread_detector = threading.Thread(target=detector, daemon=True)
    thread_detector.start()

    comando_ffmpeg = [
        ffmpeg, "-hide_banner", "-loglevel", "error",
        "-f", "dshow", "-sample_rate", "48000", "-channels", "2",
        "-i", f"audio={dispositivo}",
        "-ac", "1", "-ar", str(TAXA),
        "-f", "s16le", "pipe:1"
    ]
    processo = subprocess.Popen(
        comando_ffmpeg,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0
    )

    try:
        time.sleep(0.5)
        if processo.poll() is not None:
            erro = processo.stderr.read().decode("utf-8", "replace").strip()
            raise RuntimeError(f"O FFmpeg falhou ao abrir o microfone: {erro[:200]}")

        while True:
            bloco = ler_bloco(processo.stdout, TAMANHO_BLOCO)
            audio_16k = np.frombuffer(bloco, dtype="<i2").astype(np.int16)

            # Barge-in: se o senhor falar enquanto o Jarvis responde, cala a voz
            # e captura a nova frase instead de descartar o áudio.
            if falando.is_set():
                buffer_recente.append(audio_16k.copy())
                # Tolerância para não interromper com o próprio som da resposta.
                if time.time() - inicio_fala[0] < 1.2:
                    continue
                if rms_de(audio_16k) > LIMIAR_INTERROMPER:
                    frames_interrupcao[0] += 1
                else:
                    frames_interrupcao[0] = 0
                if frames_interrupcao[0] >= 8:  # ~0,64 s de fala seguida
                    interromper.set()
                    ativacao.set()
                    frames_interrupcao[0] = 0
                    with lock_detect:
                        buffer_detect.clear()
                        buffer_detect.append(audio_16k.copy())
                continue

            buffer_recente.append(audio_16k.copy())
            with lock_detect:
                buffer_detect.append(audio_16k.copy())

            rms = rms_de(audio_16k)

            # openWakeWord com limite 0,30 e pico normalizado.
            predicao = oww.predict(
                normalizar_pico(audio_16k),
                patience={"hey_jarvis": 3},
                threshold={"hey_jarvis": LIMIAR_WAKE},
            )
            score = predicao.get("hey_jarvis", 0)
            if score > LIMIAR_WAKE:
                ativacao.set()

            # Janela de diálogo: dispensa "Jarvis" por 15 s após falar.
            if time.time() < conversa_ate[0] and time.time() - ultima_fala[0] > 1.5:
                if rms > 1200.0:
                    frames_voz[0] += 1
                else:
                    frames_voz[0] = 0
                if frames_voz[0] >= 6:  # ~0,5 s de fala seguida
                    ativacao.set()
                    frames_voz[0] = 0
            else:
                frames_voz[0] = 0

            print(
                f"\r[Volume: {rms:7.1f}] [hey_jarvis: {score:.2f}] "
                f"[ouvindo: {ultimo_texto[0][:25]:25}]",
                end="\r", flush=True
            )

            if ativacao.is_set():
                ativacao.clear()
                em_dialogo = time.time() < conversa_ate[0]
                print("\n[!] Diálogo contínuo." if em_dialogo
                      else "\n[!] 'Jarvis' detectado! Pode falar seu pedido...")
                with lock_detect:
                    buffer_detect.clear()

                cmd_mono = gravar_ate_silencio(
                    processo, buffer_recente, TAMANHO_BLOCO, TAXA
                )

                print("Transcrevendo sua voz...")
                segmentos, _ = whisper.transcribe(
                    cmd_mono,
                    language="pt",
                    initial_prompt=PROMPT_PT,
                    beam_size=1,
                )
                texto_falado = " ".join([s.text for s in segmentos]).strip()
                print(f"Você disse: '{texto_falado}'")

                if texto_falado:
                    if any(p in texto_falado.lower() for p in ["desligar", "encerrar", "sair"]):
                        falar("Desligando sistemas. Até logo, Senhor.")
                        break
                    imediata = resposta_local(texto_falado)
                    if imediata:
                        falar_local(imediata)  # resposta local: fala na hora
                    else:
                        resposta = chamar_opencode(texto_falado)
                        if not falar_local(resposta):  # fala direta, sem esperar edge-tts
                            falar(resposta)
                else:
                    falar("Não entendi o comando, Senhor.")

                buffer_recente.clear()
    finally:
        parar.set()
        processo.terminate()
        try:
            processo.wait(timeout=5)
        except subprocess.TimeoutExpired:
            processo.kill()
