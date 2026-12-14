"""Audio: edge-tts, voz local do Windows e ouvido com FFmpeg."""
import asyncio
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import uuid
from collections import deque

import edge_tts
import numpy as np

from .config import (
    BLOCO_OUVIDO,
    DLL_SPEECH,
    FRAMES_FALA,
    FRAMES_INTERRUPCAO,
    LIMIAR_FALA,
    LIMIAR_INTERRUPCAO,
    LIMIAR_WAKE,
    LIMITE_FRASE,
    LOG,
    MODELO_WHISPER,
    PASTA_AUDIO,
    PITCH,
    PRE_BUFFER,
    PROMPT_PT,
    RATE,
    SILENCIO_FIM,
    TAXA_OUVIDO,
    VOZ,
    VOZ_LOCAL,
)
from .estado import (
    definir_status,
    fila_comandos_ui,
    inicio_fala,
    modo_continuo,
    ouvido_ativo,
    ouvido_ocupado,
    publicar,
    tempos_etapas,
)

fila_tts = queue.Queue()


tts_estados = {}


trava_tts = threading.Lock()


tts_encerrando = [False]


def gerar_mp3_memoria(texto):
    """Converte texto em bytes MP3 com edge-tts, fora do caminho do disco."""
    inicio = time.time()
    async def gerar():
        communicate = edge_tts.Communicate(texto, VOZ, pitch=PITCH, rate=RATE)
        partes = []
        async for parte in communicate.stream():
            if parte["type"] == "audio":
                partes.append(parte["data"])
        return b"".join(partes)

    loop = asyncio.new_event_loop()
    try:
        dados = loop.run_until_complete(gerar())
        tempos_etapas["TTS"] = round(time.time() - inicio, 2)
        print(f"[T4-TTS-VOZ] {time.time() - inicio:.2f}s ({len(texto)} chars)", flush=True)
        return dados
    finally:
        loop.close()


def worker_tts():
    """Thread única: frase 2 é gerada enquanto a frase 1 está tocando."""
    while True:
        item = fila_tts.get()
        if item is None:
            fila_tts.task_done()
            break
        chave, texto = item
        if tts_encerrando[0]:
            with trava_tts:
                registrado = tts_estados.get(chave)
                if registrado is not None:
                    registrado["dados"] = b""
                    registrado["pronto"].set()
            fila_tts.task_done()
            continue
        try:
            dados = gerar_mp3_memoria(texto)
        except Exception as erro:
            print(f"[TTS] falha: {erro}", flush=True)
            dados = b""
        with trava_tts:
            registrado = tts_estados.get(chave)
            if registrado is not None:
                registrado["dados"] = dados
        if registrado is not None:
            registrado["pronto"].set()
        fila_tts.task_done()


def agendar_tts(texto):
    """Enfileira a frase e devolve a URL do áudio já preparado em memória."""
    chave = uuid.uuid4().hex
    registrado = {"pronto": threading.Event(), "dados": None}
    with trava_tts:
        tts_estados[chave] = registrado
        while len(tts_estados) > 24:
            tts_estados.pop(next(iter(tts_estados)))
    fila_tts.put((chave, str(texto)[:400]))
    return f"/api/tts/{chave}"


def encerrar_worker_tts():
    """Envia o sinal de parada e espera a fila terminar antes do Python sair."""
    tts_encerrando[0] = True
    fila_tts.put(None)
    try:
        fila_tts.join()
    except Exception:
        pass


def gerar_audio(texto):
    """Gera o MP3 com edge-tts limpo e devolve o nome do arquivo."""
    nome = f"resposta_{uuid.uuid4().hex}.mp3"
    caminho = os.path.join(PASTA_AUDIO, nome)

    async def gerar():
        communicate = edge_tts.Communicate(texto, VOZ, pitch=PITCH, rate=RATE)
        await communicate.save(caminho)

    asyncio.run(gerar())

    antigos = sorted(
        (os.path.join(PASTA_AUDIO, f) for f in os.listdir(PASTA_AUDIO) if f.endswith(".mp3")),
        key=os.path.getmtime,
        reverse=True,
    )
    for arquivo in antigos[8:]:
        try:
            os.remove(arquivo)
        except OSError:
            pass
    return nome


def falar_local(texto, nome=None):
    """Síntese Windows offline (voz Maria) — praticamente imediata."""
    try:
        if not os.path.exists(DLL_SPEECH):
            return None
        import clr

        clr.AddReference(DLL_SPEECH)
        from System.Speech.Synthesis import SpeechSynthesizer

        nome = nome or f"local_{uuid.uuid4().hex}.wav"
        sintetizador = SpeechSynthesizer()
        sintetizador.SelectVoice(VOZ_LOCAL)
        sintetizador.Rate = 1
        sintetizador.SetOutputToWaveFile(os.path.join(PASTA_AUDIO, nome))
        sintetizador.Speak(texto)
        sintetizador.Dispose()
        wavs = sorted(
            (os.path.join(PASTA_AUDIO, f) for f in os.listdir(PASTA_AUDIO)
             if f.startswith("local_") and f.endswith(".wav")),
            key=os.path.getmtime, reverse=True,
        )
        for antigo in wavs[8:]:
            try:
                os.remove(antigo)
            except OSError:
                pass
        return nome
    except Exception as erro:
        print(f"[SAPI] {erro}")
        return None


mic_diagnostico = {
    "dispositivo": None,
    "nivel": 0.0,
    "ultimo_sinal": time.time(),
    "ativo": False,
}


def encontrar_ffmpeg_hud():
    """Localiza o ffmpeg no PATH ou na pasta de pacotes do WinGet."""
    caminho = shutil.which("ffmpeg")
    if caminho:
        return caminho
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages")
    for raiz, _, arquivos in os.walk(base):
        if "ffmpeg.exe" in arquivos:
            return os.path.join(raiz, "ffmpeg.exe")
    return None


def encontrar_microfone_hud(ffmpeg):
    """Lista os dispositivos DirectShow e prefere o grupo de microfones Realtek."""
    if not ffmpeg:
        return None
    try:
        resultado = subprocess.run(
            [ffmpeg, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except Exception as erro:
        print(f"[Ouvido] FFmpeg nao listou dispositivos: {erro}", flush=True)
        return None

    texto = (resultado.stderr or "") + "\n" + (resultado.stdout or "")
    nomes = re.findall(r'"([^"]+)"\s*\(audio\)', texto)
    if not nomes:
        return None
    bloqueados = ("alto-falante", "speaker", "output", "headphone", "saída", "saida")

    def pontuar(nome):
        n = nome.lower()
        pontos = 0
        if "grupo de microfones" in n or "microphone array" in n or "mic array" in n:
            pontos += 100
        if "realtek" in n:
            pontos += 50
        if any(t in n for t in bloqueados):
            pontos -= 200
        return pontos

    melhor = max(nomes, key=pontuar)
    print(f"[Ouvido] Microfone escolhido: '{melhor}'", flush=True)
    return melhor if pontuar(melhor) > 0 else None


def comando_com_jarvis(texto):
    padrao = r"\b(hey\s+|ei\s+)?(jarvis|javes|chave)\b"
    if not re.search(padrao, texto, re.IGNORECASE):
        return None
    limpo = re.sub(padrao, " ", texto, count=1, flags=re.IGNORECASE)
    comando = " ".join(limpo.split())
    comando = re.sub(r"^(hey|ei)\s+", "", comando, flags=re.IGNORECASE)
    return comando.strip(" ,.;:!?-")


def pontuar_wake_word(predicao):
    """Extrai a pontuacao de 'hey_jarvis' tolerando saida vazia ou estranha."""
    try:
        return float((predicao or {}).get("hey_jarvis", 0) or 0)
    except (TypeError, ValueError):
        return 0.0


def prever_wake_word(oww, audio):
    """Roda o openWakeWord em versoes com e sem patience/threshold."""
    try:
        predicao = oww.predict(
            normalizar_pico(audio),
            patience={"hey_jarvis": 3},
            threshold={"hey_jarvis": LIMIAR_WAKE},
        )
    except TypeError:
        try:
            predicao = oww.predict(normalizar_pico(audio))
        except Exception:
            predicao = {}
    except Exception:
        predicao = {}
    return pontuar_wake_word(predicao)


def ler_bloco_ouvidor(stream, tamanho):
    """Le exatamente um bloco de audio; sinaliza quando o FFmpeg morre."""
    dados = bytearray()
    while len(dados) < tamanho:
        parte = stream.read(tamanho - len(dados))
        if not parte:
            raise EOFError("FFmpeg encerrou o fluxo de audio")
        dados.extend(parte)
    return bytes(dados)


def normalizar_pico(audio):
    """Ganho suave no bloco, como no voz.py, para a wake word nao sofrer com volume baixo."""
    pico = float(np.max(np.abs(audio.astype(np.int32))))
    if pico == 0:
        return audio
    fator = min(30000.0 / pico, 3.0)
    return np.clip(audio.astype(np.float32) * fator, -32768, 32767).astype(np.int16)


def transcrever_frase(modelo, pedacos):
    """faster-whisper em portugues, com normalizacao e sem alucinar silencio."""
    fala = np.concatenate(pedacos).astype(np.float32) / 32768.0
    if fala.size == 0:
        return ""
    pico = float(np.max(np.abs(fala)))
    if pico > 0.01:
        fala = np.clip(fala * min(0.9 / pico, 3.0), -1.0, 1.0)
    try:
        inicio = time.time()
        segmentos, _ = modelo.transcribe(
            fala,
            language="pt",
            initial_prompt=PROMPT_PT,
            beam_size=1,
            no_speech_threshold=0.6,
        )
        texto = " ".join(s.text for s in segmentos).strip()
        print(f"[Ouvido] transcricao em {time.time() - inicio:.2f}s", flush=True)
        return texto
    except Exception as erro:
        print(f"[Ouvido] Whisper falhou: {erro}", flush=True)
        return ""


def ouvir_local_loop():
    """Ouvido sempre ativo: wake word por padrao, modo continuo no botao MIC."""
    try:
        from faster_whisper import WhisperModel
        from openwakeword.model import Model
    except Exception as erro:
        mic_diagnostico["ativo"] = False
        print(f"[Ouvido] Dependencias ausentes (faster-whisper/openwakeword): {erro}", flush=True)
        return

    ffmpeg = encontrar_ffmpeg_hud()
    dispositivo = encontrar_microfone_hud(ffmpeg)
    if not ffmpeg or not dispositivo:
        mic_diagnostico["ativo"] = False
        print("[Ouvido] FFmpeg ou microfone nao encontrado, senhor.", flush=True)
        return

    print("[Ouvido] Carregando openWakeWord e Whisper...", flush=True)
    try:
        oww = Model(
            wakeword_models=["hey_jarvis"],
            inference_framework="onnx",
            vad_threshold=0.5,
        )
    except Exception as erro:
        mic_diagnostico["ativo"] = False
        print(f"[Ouvido] openWakeWord falhou: {erro}", flush=True)
        return
    whisper = WhisperModel(MODELO_WHISPER, device="cpu", compute_type="int8")
    mic_diagnostico.update(dispositivo=dispositivo, ativo=True, ultimo_sinal=time.time())

    comando_ffmpeg = [
        ffmpeg, "-hide_banner", "-loglevel", "error",
        "-f", "dshow", "-sample_rate", "48000", "-channels", "2",
        "-i", f"audio={dispositivo}",
        "-ac", "1", "-ar", str(TAXA_OUVIDO), "-f", "s16le", "pipe:1",
    ]

    def abrir_ffmpeg():
        return subprocess.Popen(
            comando_ffmpeg,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )

    processo = abrir_ffmpeg()
    print(
        f"[Ouvido] Ativo em '{dispositivo}' (hey_jarvis, modo "
        f"{'continuo' if modo_continuo.is_set() else 'wake word'})",
        flush=True,
    )
    time.sleep(0.5)

    pre_buffer = deque(maxlen=PRE_BUFFER)
    capturando = False
    pedacos = []
    silencio = 0.0
    inicio_frase = 0.0
    frames_fala = 0
    frames_interrupcao = 0

    try:
        while True:
            try:
                bloco = ler_bloco_ouvidor(processo.stdout, BLOCO_OUVIDO * 2)
            except EOFError:
                erro = b""
                try:
                    erro = processo.stderr.read() or b""
                except Exception:
                    pass
                print(
                    f"[Ouvido] FFmpeg parou (codigo {processo.poll()}): "
                    f"{erro.decode('utf-8', 'replace')[:200]}",
                    flush=True,
                )
                try:
                    processo.terminate()
                except Exception:
                    pass
                time.sleep(2)
                processo = abrir_ffmpeg()
                pre_buffer.clear()
                capturando = False
                pedacos = []
                continue

            audio = np.frombuffer(bloco, dtype="<i2").astype(np.int16)
            rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
            mic_diagnostico["nivel"] = rms
            if rms > LIMIAR_FALA / 2:
                mic_diagnostico["ultimo_sinal"] = time.time()

            # MIC desligado pela interface: so descarta o audio.
            if not ouvido_ativo.is_set():
                pre_buffer.clear()
                capturando = False
                pedacos = []
                continue

            # --- Jarvis falando: barge-in (falar por cima interrompe a voz) ---
            if ouvido_ocupado.is_set():
                pre_buffer.append(audio.copy())
                if time.time() - inicio_fala[0] < 1.2:
                    frames_interrupcao = 0
                    continue
                if rms > LIMIAR_INTERRUPCAO:
                    frames_interrupcao += 1
                else:
                    frames_interrupcao = 0
                if frames_interrupcao >= FRAMES_INTERRUPCAO:
                    frames_interrupcao = 0
                    print("[Ouvido] Barge-in: interrompendo o Jarvis.", flush=True)
                    publicar("bargeInLocal")
                    ouvido_ocupado.clear()
                    capturando = True
                    pedacos = list(pre_buffer)
                    silencio = 0.0
                    inicio_frase = time.time()
                continue

            # --- Capturando uma frase ja ativada ---
            if capturando:
                pedacos.append(audio.copy())
                if rms > LIMIAR_FALA / 2:
                    silencio = 0.0
                else:
                    silencio += BLOCO_OUVIDO / TAXA_OUVIDO
                if silencio >= SILENCIO_FIM or time.time() - inicio_frase > LIMITE_FRASE:
                    capturando = False
                    definir_status("TRANSCREVENDO")
                    texto = transcrever_frase(whisper, pedacos)
                    pedacos = []
                    pre_buffer.clear()
                    if texto:
                        print(f"[Ouvido] Voce disse: {texto}", flush=True)
                        if modo_continuo.is_set():
                            comando = texto
                        else:
                            comando = comando_com_jarvis(texto)
                            if comando is None:
                                comando = texto
                        if comando.strip():
                            fila_comandos_ui.put(comando.strip())
                            definir_status("PROCESSANDO")
                        else:
                            definir_status("OUVINDO")
                    else:
                        definir_status("OUVINDO")
                continue

            # --- Esperando ativacao ---
            pre_buffer.append(audio.copy())
            ativou = False
            if modo_continuo.is_set():
                if rms > LIMIAR_FALA:
                    frames_fala += 1
                else:
                    frames_fala = 0
                if frames_fala >= FRAMES_FALA:
                    frames_fala = 0
                    ativou = True
            else:
                score = prever_wake_word(oww, audio)
                if score >= LIMIAR_WAKE:
                    ativou = True

            if ativou:
                if not modo_continuo.is_set():
                    print("[Ouvido] Wake word detectada.", flush=True)
                definir_status("OUVINDO")
                publicar("acordou")
                capturando = True
                pedacos = list(pre_buffer)
                silencio = 0.0
                inicio_frase = time.time()
    finally:
        try:
            processo.terminate()
        except Exception:
            pass


def iniciar_ouvido():
    """Inicia o ouvido local; se ele cair, fica registrado no log."""
    try:
        ouvir_local_loop()
    except Exception:
        LOG.exception("O ouvido local parou")
        mic_diagnostico["ativo"] = False
