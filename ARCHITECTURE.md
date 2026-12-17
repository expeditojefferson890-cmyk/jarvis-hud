# Arquitetura

## Visao geral

O J.A.R.V.I.S. e um aplicativo local para Windows. Nao ha servidor remoto:
a HUD roda em `127.0.0.1`, em uma porta livre escolhida a cada execucao, e
exige um token aleatorio em toda escrita.

```
hud_jarvis.py  ->  jarvis.servidor.main()
                         |
                         +-- Flask/Waitress (127.0.0.1:porta)
                         +-- janela nativa (pywebview)
                         +-- ouvido local (FFmpeg + openWakeWord + faster-whisper)
                         +-- fila de TTS (edge-tts / voz local do Windows)
                         |
                         +-- cerebro (Gemini -> Groq -> OpenRouter)
                         +-- ferramentas (noticias, e-mails, OpenCode, trava)
                         +-- memoria (SQLite + cache)
```

## Modulos

| Modulo | Responsabilidade |
| --- | --- |
| `jarvis/config.py` | Caminhos, logging rotativo, leitura do `.env`, constantes e versao. |
| `jarvis/texto.py` | Normalizacao, respostas locais, limpeza e divisao de frases. |
| `jarvis/estado.py` | Eventos, fila de comandos da interface e estado compartilhado. |
| `jarvis/memoria.py` | Historico em SQLite, cache de respostas e audio em cache. |
| `jarvis/ferramentas.py` | Noticias, e-mails, OpenCode e trava de dupla confirmacao. |
| `jarvis/cerebro.py` | Gemini, Groq, OpenRouter, prompts e streaming NDJSON. |
| `jarvis/audio.py` | edge-tts, voz local, captura FFmpeg, filtro/AGC/VAD adaptativo, wake word e barge-in. |
| `jarvis/gestos_globais.py` | Processo separado que controla o mouse do Windows por gestos (MediaPipe/OpenCV). |
| `jarvis/saude.py` | Diagnostico resumido para a HUD e para `/api/saude`. |
| `jarvis/demo.py` | Modo demonstracao: respostas ficticias sem credenciais, rede ou microfone. |
| `jarvis/servidor.py` | Rotas Flask, token local, permissao de camera do WebView2 e ponto de entrada. |
| `jarvis/web/` | HTML, CSS e JavaScript da HUD. |
| `jarvis/web/gestos/` | MediaPipe HandLandmarker local: modulo JS, WASM e modelo de maos. |

## Gestos

O controle por gestos e opcional e roda inteiramente no cliente:

- `vision_bundle.mjs`, o WASM e `hand_landmarker.task` sao servidos pelo proprio
  Flask em `/static/gestos/`; nenhum download externo em tempo de execucao.
- `gestos.js` abre a camera apenas no botao, le os 21 pontos da mao, classifica
  o gesto (_aberta_, _apontando_, _pinca_, _punho_) e move um cursor sobre a HUD.
- O zoom de duas maos e publicado em `window.zoomGesto` e consumido pelo desenho
  do reator em `app.js`.
- Na janela nativa, `habilitar_camera_webview` registra `PermissionRequested` no
  WebView2 e libera camera e microfone so para a HUD local. Sem esse handler o
  Chromium nega a camera por padrao.
- O **controle global** sobe em processo proprio pelo botao *NOTEBOOK* (rota
  `POST /api/gestos_globais`, protegida pelo token local). O servidor guarda o
  PID e o log em `logs/gestos_globais.log`, e `atexit` encerra o filho quando a
  HUD fecha. O processo usa OpenCV (backend MSMF, com DirectShow como reserva)
  + HandLandmarker Python com o mesmo modelo `.task`, move o cursor via
  `SetCursorPos` pela area virtual de todos os monitores, clica via
  `mouse_event` e para com `Ctrl+Alt+Q`. A camera e exclusiva: a HUD desliga a
  previa antes de ligar o controle global e vice-versa.

## Ouvido

O laco em `audio.py` passa cada bloco do FFmpeg por um passa-alta de 70 Hz,
calcula o RMS e adapta o piso de ruido com media movel apenas em blocos sem
fala. O limiar de fala sobe com o ruido (nunca abaixo do base) e o de barge-in
acompanha o mesmo piso. A wake word recebe ganho adaptativo por RMS limitado
pelo pico; o Whisper recebe a frase normalizada e ignora silencio abaixo do
piso para nao alucinar. `JARVIS_MIC` forca o aparelho pelo trecho do nome.

## Fluxo de uma pergunta

1. A interface envia `POST /api/chat` com `X-Jarvis-Token`.
2. O servidor tenta resposta local e cache.
3. Sem resposta imediata, consulta o Gemini; se falhar, cai para Groq e depois
   para OpenRouter.
4. Ferramentas sao executadas apenas quando o modelo pede.
5. A resposta volta em NDJSON, frase por frase, e cada frase enfileira um MP3.
6. O historico e gravado em `memoria.db` e o cache em `hud_cache.json`.

## Limites de confianca

- `.env`, `credentials.json` e `token.json` sao segredos locais e nunca vao
  para o Git.
- Conteudo de e-mail, noticia e pagina web e dado nao confiavel. Ele pode
  informar a resposta, mas nunca autoriza uma ferramenta sozinho.
- Acoes destrutivas (excluir, mover, editar, enviar) exigem duas confirmacoes
  explicitas do Senhor e expiram em 90 segundos.
- O servidor escuta apenas `127.0.0.1`; o token impede CSRF de outro site
  aberto na mesma maquina.
- A camera dos gestos so abre por pedido explicito, processa o esqueleto da mao
  localmente e nao grava video; nenhum quadro sai da maquina.

## Decisoes

- IDs de e-mail em texto: o Gmail usa IDs de mensagem, nao numeros de sequencia.
- Waitress em vez do servidor de desenvolvimento do Flask.
- Log rotativo em `logs/hud.log` e historico em SQLite para sobreviver a reinicio.
- Um unico pacote Python, sem framework de interface: menos dependencia, menos
  superficie de falha.
- Modo demonstracao (`--demo`) desvia o nucleo, o ouvido e a rede, para que a HUD
  possa ser avaliada sem credencial alguma.
