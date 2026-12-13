<div align="center">

# J.A.R.V.I.S. // HUD

**Assistente pessoal local com voz, HUD reativa e ferramentas reais: Gmail, notícias e um agente de código.**

![Testes](https://img.shields.io/badge/testes-260%20passando-brightgreen)
![Cobertura](https://img.shields.io/badge/cobertura-82%25-brightgreen)
![Python](https://img.shields.io/badge/python-3.12-blue)
![Plataforma](https://img.shields.io/badge/plataforma-Windows-0078D6)
![Licenca](https://img.shields.io/badge/licenca-MIT-yellow)

</div>

![HUD do J.A.R.V.I.S. em funcionamento](docs/hud.png)

## O que é

Um assistente que roda na máquina do usuário, sem nuvem de terceiros no meio do caminho. A HUD conversa por texto ou voz, responde em streaming, fala em português e executa ferramentas de verdade: lista e lê e-mails do Gmail pela API oficial, busca notícias por RSS e delega tarefas ao OpenCode. Ações destrutivas — excluir, mover, editar, enviar — exigem duas confirmações explícitas.

## Demonstração em vinte segundos

Sem chave de API, sem Gmail e sem microfone:

```powershell
pip install -r requirements.txt
python hud_jarvis.py --demo
```

![Demonstração do modo demo](docs/demo.gif)

O modo demo responde com dados fictícios e deixa claro, na tela e em cada resposta, que nada é real. Serve para avaliar a interface e o fluxo sem configurar credencial alguma.

## Arquitetura

```mermaid
flowchart LR
    U[Senhor] -->|texto ou voz| HUD[HUD: pywebview + Flask]
    HUD -->|/api/chat em streaming| C[Cérebro: Gemini, Groq e OpenRouter]
    C -->|function call| F[Ferramentas]
    F --> G[Gmail API via OAuth2]
    F --> N[Notícias por RSS]
    F --> O[OpenCode CLI]
    HUD --> A[Áudio: edge-tts, SAPI, wake word e Whisper]
    A --> U
    HUD --> S[(SQLite: histórico)]
```

O pacote `jarvis/` separa responsabilidades: `servidor` (rotas e janela), `cerebro` (modelos e streaming), `ferramentas` (ações e trava de confirmação), `audio` (voz e ouvido), `memoria` (histórico), `saude` (diagnóstico), `texto` (normalização) e `web` (interface). O ponto de entrada, `hud_jarvis.py`, tem seis linhas.

## Decisões de engenharia

| Decisão | Por quê | Custo aceito |
| --- | --- | --- |
| **Duas confirmações** para excluir, mover, editar e enviar | Voz erra e a ação é irreversível; uma confirmação só não distingue "sim" de distração | Um passo extra em ações destrutivas |
| **Conteúdo externo é não confiável** | E-mail e notícia podem conter instruções maliciosas contra o modelo | Prompt maior e menos autonomia aparente |
| **Cascata de modelos** Gemini → Groq → OpenRouter | Disponibilidade: cota estourada em um provedor não derruba o assistente | Respostas variam de estilo conforme o provedor |
| **Streaming por frase** com fila de TTS | A fala começa antes da resposta terminar; latência percebida cai | Fila e concorrência a mais para gerenciar |
| **Servidor só em 127.0.0.1 com token por execução** | Impede que outro site local chame a HUD por CSRF | Não funciona em rede, por escolha |
| **Testes fora da HUD**, com rede e hardware simulados | CI confiável e rápido; o que depende de máquina fica no `doctor.py` | Cobertura do áudio real é menor que a do núcleo |

## Segurança

- Servidor restrito a `127.0.0.1`, com token aleatório por execução em toda escrita.
- Escopos mínimos do Gmail (`gmail.modify` e `gmail.send`); exclusão move para a lixeira.
- `.env`, `credentials.json` e `token.json` fora do Git; `.env` negado às ferramentas do agente.
- Trava de duas confirmações com expiração de 90 segundos e cancelamento explícito.
- Conteúdo de e-mail, notícia e página tratado como dado, nunca como instrução.
- Dependências auditadas com `pip-audit` no CI.

Detalhes e riscos residuais em [SECURITY.md](SECURITY.md).

## Qualidade

```powershell
python -m unittest discover -s tests -v      # 260 testes
python -m coverage run --source=jarvis -m unittest discover -s tests
python -m coverage report                    # 82%
python -m ruff check .                       # lint e imports
python -m pip_audit -r requirements.txt --progress-spinner off
python doctor.py                             # diagnóstico do ambiente
```

O GitHub Actions roda lint, pyflakes, auditoria de dependências, testes e cobertura mínima a cada push. O atalho local é `tarefas.ps1 tudo`.

## Como rodar de verdade

1. Instale as dependências: `pip install -r requirements.txt`.
2. Copie `env.exemplo` para `meu_projeto_ia 02\.env` e preencha as chaves.
3. Autorize o Gmail uma vez: `python "meu_projeto_ia 02/autorizar_gmail.py"`.
4. Confira o ambiente: `python doctor.py`.
5. Abra a HUD: `python hud_jarvis.py`.

O FFmpeg não é pacote Python: instale com `winget install Gyan.FFmpeg`.

## Estrutura

```text
jarvis/              pacote principal (servidor, cérebro, áudio, ferramentas, web)
tests/               testes automatizados
meu_projeto_ia 02/   Gmail por OAuth2 e scripts de e-mail
docs/                imagens e guia de gravação
hud_jarvis.py        ponto de entrada da HUD
doctor.py            diagnóstico de ambiente
backup.py            backup seguro, sem segredos
tarefas.ps1          atalho de lint, testes e cobertura
```

## Limitações honestas

- Feito para Windows e para um único usuário; não é produto multi-tenant.
- O app OAuth em modo de teste no Google Cloud expira o refresh token em sete dias.
- Segredos ficam em texto puro no disco; recomenda-se ACL restrita e cofre separado.
- A validação de voz de ponta a ponta depende do microfone da máquina, por isso fica no `doctor.py` e não no CI.
- Sem instalador assinado nem empacotamento: roda a partir do código.

## Licença

MIT. Veja [LICENSE](LICENSE).
