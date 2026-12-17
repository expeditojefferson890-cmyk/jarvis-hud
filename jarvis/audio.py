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


PISO_SILENCIO_RMS = 25.0
RMS_ALVO_WAKE = 3200.0
GANHO_MAXIMO_WAKE = 6.0
RMS_ALVO_WHISPER = 0.10
PISO_FALA_WHISPER = 0.0015
CORTE_PASSA_ALTA = 70.0
FATOR_LIMIAR_RUIDO = 3.0
FATOR_LIMIAR_INTERRUPCAO = 5.0
RUIDO_MAXIMO = 5000.0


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
    "ruido": 0.0,
    "limiar": 0.0,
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


def encontrar_microfone_hud(ffmpeg, preferido=None):
    """Lista os dispositivos DirectShow e prefere o grupo de microfones Realtek.

    JARVIS_MIC (ou o argumento preferido) forca um aparelho pelo trecho do nome.
    """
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
    escolha_forcada = (preferido or os.environ.get("JARVIS_MIC", "")).strip()
    if escolha_forcada:
        for nome in nomes:
            if escolha_forcada.lower() in nome.lower():
                print(
                    f"[Ouvido] Microfone escolhido por JARVIS_MIC: '{nome}'",
                    flush=True,
                )
                return nome
        print(
            f"[Ouvido] JARVIS_MIC='{escolha_forcada}' nao encontrado; escolhendo automaticamente.",
            flush=True,
        )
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


def normalizar_pico(
    audio,
    ganho_maximo=GANHO_MAXIMO_WAKE,
    rms_alvo=RMS_ALVO_WAKE,
    piso=PISO_SILENCIO_RMS,
):
    """Ganho adaptativo por RMS para a wake word, sem amplificar silencio.

    Remove o deslocamento DC, limita o ganho pelo pico e so amplifica: fala
    alta nao e atenuada nem estourada. Blocos abaixo do piso ficam como estao.
    """
    dados = np.asarray(audio, dtype=np.float32)
    if dados.size == 0:
        return dados.astype(np.int16)
    dados = dados - float(np.mean(dados))
    pico = float(np.max(np.abs(dados)))
    if pico <= 0.0:
        return np.zeros(dados.shape, dtype=np.int16)
    rms = float(np.sqrt(np.mean(dados ** 2)))
    if rms < piso:
        return np.clip(np.rint(dados), -32768, 32767).astype(np.int16)
    ganho = min(rms_alvo / rms, (0.92 * 32767.0) / pico, float(ganho_maximo))
    ganho = max(1.0, ganho)
    return np.clip(np.rint(dados * ganho), -32768, 32767).astype(np.int16)


class FiltroPassaAlta:
    """Passa-alta de primeira ordem para tirar zumbido e ruido de baixa frequencia."""

    def __init__(self, taxa=TAXA_OUVIDO, corte=CORTE_PASSA_ALTA):
        dt = 1.0 / float(taxa)
        rc = 1.0 / (2.0 * np.pi * float(corte))
        self.alpha = rc / (rc + dt)
        self.x_anterior = 0.0
        self.y_anterior = 0.0

    def reset(self):
        self.x_anterior = 0.0
        self.y_anterior = 0.0

    def processar(self, audio):
        dados = np.asarray(audio, dtype=np.float32)
        if dados.size == 0:
            return dados.astype(np.int16)
        saida = np.empty(dados.shape, dtype=np.float32)
        alpha = self.alpha
        x_ant = self.x_anterior
        y_ant = self.y_anterior
        for indice, amostra in enumerate(dados):
            saida[indice] = alpha * (y_ant + amostra - x_ant)
            x_ant = float(amostra)
            y_ant = float(saida[indice])
        self.x_anterior = x_ant
        self.y_anterior = y_ant
        return np.clip(np.rint(saida), -32768, 32767).astype(np.int16)


def atualizar_ruido(ruido, rms, suavizacao=0.05, teto=RUIDO_MAXIMO):
    """Media movel do ruido de fundo (so deve ser chamada em blocos sem fala)."""
    rms = max(0.0, float(rms))
    if ruido is None:
        return min(rms, teto)
    atual = (1.0 - suavizacao) * float(ruido) + suavizacao * rms
    return min(teto, max(0.0, atual))


def limiar_fala_adaptativo(
    ruido,
    base=LIMIAR_FALA,
    fator=FATOR_LIMIAR_RUIDO,
    maximo=RUIDO_MAXIMO,
):
    """Sobe o limiar quando ha ruido de fundo, sem nunca ficar abaixo do base."""
    valor = max(float(base), float(ruido) * float(fator))
    return min(float(maximo), valor)


def limiar_interrupcao_adaptativo(
    ruido,
    base=LIMIAR_INTERRUPCAO,
    fator=FATOR_LIMIAR_INTERRUPCAO,
    maximo=20000.0,
):
    valor = max(float(base), float(ruido) * float(fator))
    return min(float(maximo), valor)


def normalizar_fala(
    fala,
    rms_alvo=RMS_ALVO_WHISPER,
    ganho_maximo=4.0,
):
    """Normaliza a frase em float para o Whisper, removendo DC e limitando o pico."""
    dados = np.asarray(fala, dtype=np.float32).reshape(-1)
    if dados.size == 0:
        return dados
    dados = dados - float(np.mean(dados))
    pico = float(np.max(np.abs(dados)))
    if pico <= 0.0:
        return dados
    rms = float(np.sqrt(np.mean(dados ** 2)))
    if rms <= 0.0:
        return dados
    ganho = min(rms_alvo / rms, 0.95 / pico, float(ganho_maximo))
    return np.clip(dados * ganho, -1.0, 1.0).astype(np.float32)


def transcrever_frase(modelo, pedacos):
    """faster-whisper em portugues, com normalizacao e sem alucinar silencio."""
    if not pedacos:
        return ""
    fala = np.concatenate(pedacos).astype(np.float32) / 32768.0
    if fala.size == 0:
        return ""
    fala = fala - float(np.mean(fala))
    rms = float(np.sqrt(np.mean(fala ** 2)))
    if rms < PISO_FALA_WHISPER:
        return ""
    fala = normalizar_fala(fala)
    try:
        inicio = time.time()
        segmentos, _ = modelo.transcribe(
            fala,
            language="pt",
            initial_prompt=PROMPT_PT,
            beam_size=1,
            no_speech_threshold=0.6,
            condition_on_previous_text=False,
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
    filtro = FiltroPassaAlta()
    ruido = LIMIAR_FALA / 3.0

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
                filtro.reset()
                ruido = LIMIAR_FALA / 3.0
                continue

            bruto = np.frombuffer(bloco, dtype="<i2").astype(np.int16)
            audio = filtro.processar(bruto)
            rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
            limiar_fala = limiar_fala_adaptativo(ruido)
            limiar_interrupcao = limiar_interrupcao_adaptativo(ruido)
            mic_diagnostico["nivel"] = rms
            mic_diagnostico["ruido"] = round(ruido, 1)
            mic_diagnostico["limiar"] = round(limiar_fala, 1)
            if rms > limiar_fala / 2:
                mic_diagnostico["ultimo_sinal"] = time.time()

            # MIC desligado pela interface: so descarta o audio.
            if not ouvido_ativo.is_set():
                pre_buffer.clear()
                capturando = False
                pedacos = []
                continue

            # Sem fala capturada, o piso de ruido acompanha o ambiente.
            if not capturando and rms < limiar_fala:
                ruido = atualizar_ruido(ruido, rms)

            # --- Jarvis falando: barge-in (falar por cima interrompe a voz) ---
            if ouvido_ocupado.is_set():
                pre_buffer.append(audio.copy())
                if time.time() - inicio_fala[0] < 1.2:
                    frames_interrupcao = 0
                    continue
                if rms > limiar_interrupcao:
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
                if rms > limiar_fala * 0.55:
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
                if rms > limiar_fala:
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
