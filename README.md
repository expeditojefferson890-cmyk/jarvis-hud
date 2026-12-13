# J.A.R.V.I.S. — assistente pessoal local

HUD nativa (pywebview + Flask) com ouvido local, cérebro em nuvem e ferramentas de
e-mail/notícias/arquivos. Interface holográfica em `hud_jarvis.py`, com três modos de
entrada que funcionam juntos: wake word, microfone contínuo e texto.

## Requisitos

- Windows 10/11 com WebView2 (já vem no sistema atualizado).
- Python 3.11 ou superior.
- FFmpeg no PATH (ou instalado via WinGet: `winget install Gyan.FFmpeg`).
- Credenciais no `.env` (nunca versionado):
  - `GMAIL_EMAIL` (conta do Gmail)
  - `GEMINI_API_KEY` (cérebro principal), `GROQ_API_KEY` (cérebro rápido)
  - `OPENROUTER_API_KEY` (reserva)
- Autorização do Gmail por OAuth2: `credentials.json` em `meu_projeto_ia 02/`,
  baixado do Google Cloud como cliente do tipo "Aplicativo para computador".
  O `token.json` é gerado na primeira autorização. Ambos ficam fora do Git.

## Instalação

```powershell
python -m pip install -r requirements.txt
ffmpeg -version
python "meu_projeto_ia 02/autorizar_gmail.py"
```

O último comando abre o navegador uma única vez; depois disso o token é renovado
sozinho. Se a autorização for revogada, rode-o de novo.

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

- `hud_jarvis.py`: ponto de entrada; a implementação vive no pacote `jarvis/`.
- `jarvis/config.py`: caminhos, logging, `.env` e constantes.
- `jarvis/memoria.py`: histórico em SQLite e cache de respostas.
- `jarvis/estado.py`: estado compartilhado entre servidor, ouvido e interface.
- `jarvis/ferramentas.py`: notícias, e-mails, OpenCode e a trava de dupla confirmação.
- `jarvis/cerebro.py`: Gemini, Groq e a reserva OpenRouter, com guarda contra
  injeção de prompt em conteúdo de e-mail e notícia.
- `jarvis/audio.py`: edge-tts, voz local do Windows e ouvido com FFmpeg.
- `jarvis/saude.py`: diagnóstico exibido na HUD e em `/api/saude`.
- `jarvis/servidor.py`: rotas Flask/Waitress e janela nativa.
- `jarvis/web/`: `index.html`, `style.css` e `app.js` separados.
- `meu_projeto_ia 02/gerenciador_emails.py`: API do Gmail com OAuth2 (IDs em texto).
- `doctor.py`: diagnóstico do ambiente (pacotes, FFmpeg, credenciais, porta, microfone).
- `tests/`: 187 testes automatizados de áudio, cérebro, clima, rotas, trava de
  confirmação, doutor, Gmail, memória, notícias, saúde e texto.
- `logs/hud.log`: log rotativo (3 arquivos de 1 MB); `memoria.db`: últimas falas em SQLite.
- `legado/`: versões antigas (`painel.py`, `ouvido_hud.py`, cópias da HUD) guardadas fora do caminho
  de execução.

## Estrutura de pastas

```
hud_jarvis.py        ponto de entrada da HUD
jarvis/              pacote: config, memoria, estado, ferramentas, cerebro, audio, saude, servidor
jarvis/web/          HTML, CSS e JavaScript da interface
jarvis.py            atalho de voz por OpenCode
voz.py               assistente de voz no terminal
noticias.py          boletim por RSS
doctor.py            diagnóstico do ambiente
requirements.txt     dependências com versões fixas
requirements-test.txt dependências de teste e lint
pyproject.toml       ruff, cobertura e metadados
.github/             CI e Dependabot
tests/               testes (unittest)
logs/                log rotativo da HUD
legado/              código antigo, não executado
meu_projeto_ia 02/   e-mails (OAuth), scripts e credenciais fora do Git
```

## Segurança

- O servidor escuta apenas em `127.0.0.1`, com token local por execução.
- Exclusão, edição, movimentação e envio exigem **duas confirmações** explícitas.
- O `.env` é negado às ferramentas de arquivo do agente.
- Movimentação destrutiva de arquivos só mediante pedido explícito.

## Testes e qualidade

```powershell
python -m unittest discover -s tests -v
python -m coverage run --source=jarvis -m unittest discover -s tests
python -m coverage report
python -m ruff check .
python -m pip_audit -r requirements.txt --progress-spinner off
python doctor.py
```

Atalho único para tudo isso: `powershell -ExecutionPolicy Bypass -File tarefas.ps1`,
ou `tarefas.ps1 testes`, `tarefas.ps1 lint`, `tarefas.ps1 cobertura`,
`tarefas.ps1 backup`.

O GitHub Actions (`.github/workflows/ci.yml`) roda lint, pyflakes, auditoria de
vulnerabilidades, testes e cobertura mínima a cada push. A configuração fica em
`pyproject.toml` (ruff, cobertura e metadados). Os hooks locais de
`.pre-commit-config.yaml` rodam os mesmos checks antes do commit; instale uma
vez com `python -m pre_commit install`.

## Backup seguro

```powershell
python backup.py
python backup.py --destino "G:\Meu Drive\Jarvis"
python backup.py --com-historico
```

O `.zip` gerado contém apenas código, documentação e testes. Ficam de fora, por
decisão explícita: `.env`, `credentials.json`, `token.json`, `memoria.db`,
`hud_cache.json`, logs, áudio, caches e o `.git` (salvo com `--com-historico`).
Guarde os segredos à parte, em cofre ou pacote com senha, e prefira um
repositório privado para manter histórico de versões.

## Documentação

- `ARCHITECTURE.md`: módulos, fluxo de uma pergunta e limites de confiança.
- `SECURITY.md`: modelo de ameaça, controles e riscos residuais.
- `TROUBLESHOOTING.md`: o que fazer quando a HUD, o áudio ou o Gmail falham.
- `CHANGELOG.md`: histórico de versões.

## Autostart

`Jarvis_Segundo_Plano.vbs` inicia `pythonw hud_jarvis.py` em segundo plano no
logon. Para o assistente de terminal, troque conscientemente por `voz.py`.

## Limitações conhecidas

- O Gmail usa OAuth2 e a API oficial; se o Google expirar ou revogar o acesso,
  rode novamente `python "meu_projeto_ia 02/autorizar_gmail.py"`.
- Enquanto o app OAuth estiver em modo "Testing" no Google Cloud, o refresh
  token expira em sete dias; publique o app ou reautorize semanalmente.
- Se o microfone ficar em silêncio digital, a HUD avisa no log e na telemetria;
  verifique o mudo físico e a permissão de microfone do Windows.
- O `.env` e o `token.json` ficam em texto puro no disco; restrinja a ACL e
  mantenha uma cópia de segurança fora do computador.
