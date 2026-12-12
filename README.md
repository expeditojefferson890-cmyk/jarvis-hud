# J.A.R.V.I.S. — assistente pessoal local

HUD nativa (pywebview + Flask) com ouvido local, cérebro em nuvem e ferramentas de
e-mail/notícias/arquivos. Interface holográfica em `hud_jarvis.py`, com três modos de
entrada que funcionam juntos: wake word, microfone contínuo e texto.

## Requisitos

- Windows 10/11 com WebView2 (já vem no sistema atualizado).
- Python 3.11 ou superior.
- FFmpeg no PATH (ou instalado via WinGet: `winget install Gyan.FFmpeg`).
- Credenciais no `.env` (nunca versionado):
  - `GMAIL_EMAIL`, `GMAIL_APP_PASSWORD` (IMAP/SMTP)
  - `GEMINI_API_KEY` (cérebro principal), `GROQ_API_KEY` (cérebro rápido)
  - `OPENROUTER_API_KEY` (reserva)

## Instalação

```powershell
python -m pip install -r requirements.txt
ffmpeg -version
```

## Como rodar

```powershell
python hud_jarvis.py
```

A janela abre maximizada. O ouvido local inicia junto:

- **Modo wake word (padrão):** diga "Jarvis" e depois o comando.
- **MIC contínuo:** clique em MIC (ou CONTÍNUO) para transcrever qualquer fala.
- **Texto:** digite na barra inferior e pressione ENVIAR.

Falar por cima da resposta interrompe a voz (barge-in).

## Outros pontos de entrada

| Arquivo | Função |
| --- | --- |
| `voz.py` | Assistente de voz no terminal, com wake word e Whisper, sem interface. |
| `jarvis.py` | Atalho de voz que delega o texto ao `opencode run`. |
| `noticias.py` | Boletim de manchetes por RSS. |
| `meu_projeto_ia 02/ler_emails.py` | Lista os últimos 10 e-mails (somente leitura). |

## Arquitetura

- `hud_jarvis.py`: servidor Flask sobre Waitress, interface (HTML/CSS/JS embutidos), captura de áudio,
  cérebro (Gemini com reserva OpenRouter/Groq) e ferramentas.
- `meu_projeto_ia 02/gerenciador_emails.py`: IMAP/SMTP por UID (identificador estável).
- `tests/`: testes automatizados das travas de confirmação, do IMAP por UID e da memória.
- `logs/hud.log`: log rotativo (3 arquivos de 1 MB); `memoria.db`: últimas falas em SQLite.
- `legado/`: versões antigas (`painel.py`, `ouvido_hud.py`, cópias da HUD) guardadas fora do caminho
  de execução.

## Estrutura de pastas

```
hud_jarvis.py        HUD principal
jarvis.py            atalho de voz por OpenCode
voz.py               assistente de voz no terminal
noticias.py          boletim por RSS
requirements.txt     dependências com versões fixas
tests/               testes (unittest)
logs/                log rotativo da HUD
legado/              código antigo, não executado
```

## Segurança

- O servidor escuta apenas em `127.0.0.1`, com token local por execução.
- Exclusão, edição, movimentação e envio exigem **duas confirmações** explícitas.
- O `.env` é negado às ferramentas de arquivo do agente.
- Movimentação destrutiva de arquivos só mediante pedido explícito.

## Testes

```powershell
python -m unittest discover -s tests -v
```

## Limitações conhecidas

- O Gmail usa senha de aplicativo; a migração para OAuth2 está pendente e exige
  credencial criada no Google Cloud pelo proprietário.
- Se o microfone ficar em silêncio digital, a HUD avisa no log e na telemetria;
  verifique o mudo físico e a permissão de microfone do Windows.
