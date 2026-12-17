<div align="center">

# J.A.R.V.I.S. // HUD

**Assistente pessoal local com voz, HUD reativa e ferramentas reais: Gmail, notícias e um agente de código.**

![Testes](https://img.shields.io/badge/testes-376%20passando-brightgreen)
![Cobertura](https://img.shields.io/badge/cobertura-87%25-brightgreen)
![Python](https://img.shields.io/badge/python-3.12-blue)
![Plataforma](https://img.shields.io/badge/plataforma-Windows-0078D6)
![Licenca](https://img.shields.io/badge/licenca-MIT-yellow)

</div>

![HUD do J.A.R.V.I.S. em funcionamento](docs/hud.png)

## O que é

Um assistente que roda na máquina do usuário, sem nuvem de terceiros no meio do caminho. A HUD conversa por texto ou voz, responde em streaming, fala em português e executa ferramentas de verdade: lista e lê e-mails do Gmail pela API oficial, busca notícias por RSS e delega tarefas ao OpenCode. Ações destrutivas — excluir, mover, editar, enviar — exigem duas confirmações explícitas.

## Controle por gestos

A HUD também aceita a mão como controle, com a câmera processada localmente: o MediaPipe HandLandmarker roda dentro da janela, nada é enviado para fora e nenhum vídeo é gravado. A câmera só abre quando o senhor clica em **ATIVAR CÂMERA**; o botão desliga e libera o dispositivo na hora.

| Gesto | Ação |
| --- | --- |
| Mão aberta ou indicador | move o cursor dourado pela tela |
| Pinça (polegar + indicador) | clique no elemento sob o cursor |
| Punho | pausa o controle: esconde o cursor e não clica |
| Duas mãos, afastando ou aproximando | zoom no reator |

O botão **ATIVAR CÂMERA** fica no cartão *CONTROLE POR GESTOS*, na coluna direita. Se a câmera não existir ou a permissão for negada, a HUD avisa e continua funcionando normalmente. A permissão do WebView2 é liberada pela própria HUD apenas para o endereço local; no navegador, o pedido aparece uma vez.

### Controle global do notebook

Para usar a mão no computador inteiro — mesmo com o JARVIS minimizado — instale o extra opcional e clique em **NOTEBOOK: DESLIGADO** no mesmo cartão:

```powershell
pip install -r requirements-gestos.txt
```

O controle global roda em processo separado, lê a webcam localmente com o mesmo modelo `hand_landmarker.task` e move o mouse do Windows por `ctypes`: mão aberta ou indicador movem, pinça clica e punho pausa. Prefere o backend Media Foundation (MSMF) da webcam, que aqui rende cerca de 30 quadros por segundo, e funciona em todos os monitores (área virtual do Windows). **Ctrl+Alt+Q** encerra o controle a qualquer momento; fechar a HUD também encerra o processo, por segurança — minimizar não encerra. A câmera é exclusiva: ligar o controle global desliga a prévia da HUD e vice-versa, e o aplicativo Câmera do Windows não consegue usá-la enquanto o controle estiver ligado.

Se o Windows bloquear o clique onde o cursor está, a pausa é o punho. Para evitar cliques acidentais, o punho tem prioridade sobre a pinça, a pinça precisa ficar firme por três quadros seguidos, o primeiro segundo de mão detectada é ignorado para cliques e o gesto neutro não move o cursor. A câmera só é aberta quando o controle global é iniciado explicitamente, nenhum quadro é gravado e nada sai da máquina.

## Ouvido e microfone

O ouvido local (FFmpeg + openWakeWord + faster-whisper) foi endurecido para microfones ruins e ambientes barulhentos: filtro passa-alta de 70 Hz contra zumbido, ganho automático por RMS com teto de pico (sem amplificar silêncio), piso de ruído adaptativo para os limiares de fala e barge-in, e normalização da frase antes do Whisper. Para forçar um microfone específico, defina `JARVIS_MIC` com um trecho do nome do aparelho, por exemplo `JARVIS_MIC=USB`.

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
    HUD --> G2[Gestos: MediaPipe local, câmera opcional]
    HUD --> GG[Gestos globais: processo separado no Windows]
    HUD --> S[(SQLite: histórico)]
```

O pacote `jarvis/` separa responsabilidades: `servidor` (rotas e janela), `cerebro` (modelos e streaming), `ferramentas` (ações e trava de confirmação), `audio` (voz e ouvido), `gestos_globais` (mouse do notebook por gestos), `memoria` (histórico), `saude` (diagnóstico), `texto` (normalização) e `web` (interface e gestos). O ponto de entrada, `hud_jarvis.py`, tem seis linhas.

## Decisões de engenharia

| Decisão | Por quê | Custo aceito |
| --- | --- | --- |
| **Duas confirmações** para excluir, mover, editar e enviar | Voz erra e a ação é irreversível; uma confirmação só não distingue "sim" de distração | Um passo extra em ações destrutivas |
| **Conteúdo externo é não confiável** | E-mail e notícia podem conter instruções maliciosas contra o modelo | Prompt maior e menos autonomia aparente |
| **Cascata de modelos** Gemini → Groq → OpenRouter | Disponibilidade: cota estourada em um provedor não derruba o assistente | Respostas variam de estilo conforme o provedor |
| **Streaming por frase** com fila de TTS | A fala começa antes da resposta terminar; latência percebida cai | Fila e concorrência a mais para gerenciar |
| **Servidor só em 127.0.0.1 com token por execução** | Impede que outro site local chame a HUD por CSRF | Não funciona em rede, por escolha |
| **Gestos processados no cliente, câmera opcional** | Vídeo nunca sai da máquina; o botão liga e desliga o dispositivo | Modelo WASM ocupa espaço no repositório |
| **Controle global em processo separado** | Continua funcionando com a HUD minimizada e fecha junto com a HUD | Dependência opcional pesada (MediaPipe/OpenCV) e câmera exclusiva |
| **Testes fora da HUD**, com rede e hardware simulados | CI confiável e rápido; o que depende de máquina fica no `doctor.py` | Cobertura do áudio real é menor que a do núcleo |

## Segurança

- Servidor restrito a `127.0.0.1`, com token aleatório por execução em toda escrita.
- Escopos mínimos do Gmail (`gmail.modify` e `gmail.send`); exclusão move para a lixeira.
- `.env`, `credentials.json` e `token.json` fora do Git; `.env` negado às ferramentas do agente.
- Trava de duas confirmações com expiração de 90 segundos e cancelamento explícito.
- Conteúdo de e-mail, notícia e página tratado como dado, nunca como instrução.
- Câmera dos gestos só abre sob pedido explícito, processa localmente e não grava vídeo.
- Controle global só sobe por rota autenticada pelo token local (ou comando explícito), encerra com a HUD e tem atalho de parada **Ctrl+Alt+Q**.
- Dependências auditadas com `pip-audit` no CI.

Detalhes e riscos residuais em [SECURITY.md](SECURITY.md).

## Qualidade

```powershell
python -m unittest discover -s tests -v      # 376 testes
python -m coverage run --source=jarvis -m unittest discover -s tests
python -m coverage report                    # 87%
python -m ruff check .                       # lint e imports
python -m pip_audit -r requirements.txt --progress-spinner off
python doctor.py                             # diagnóstico do ambiente
```

O GitHub Actions roda lint, pyflakes, auditoria de dependências, testes e cobertura mínima a cada push. O atalho local é `tarefas.ps1 tudo`.

## Como rodar de verdade

1. Instale as dependências: `pip install -r requirements.txt`.
2. Para o controle global por gestos: `pip install -r requirements-gestos.txt`.
3. Copie `env.exemplo` para `meu_projeto_ia 02\.env` e preencha as chaves.
4. Autorize o Gmail uma vez: `python "meu_projeto_ia 02/autorizar_gmail.py"`.
5. Confira o ambiente: `python doctor.py`.
6. Abra a HUD: `python hud_jarvis.py`.

O FFmpeg não é pacote Python: instale com `winget install Gyan.FFmpeg`.

## Estrutura

```text
jarvis/              pacote principal (servidor, cérebro, áudio, ferramentas, web e gestos)
jarvis/gestos_globais.py  controle global do mouse por gestos (processo separado)
tests/               testes automatizados
meu_projeto_ia 02/   Gmail por OAuth2 e scripts de e-mail
docs/                imagens e guia de gravação
requirements-gestos.txt  dependências opcionais dos gestos globais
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
- Os gestos dependem de webcam, iluminação razoável e da permissão de câmera do Windows; o caminho feliz é validar com `python hud_jarvis.py` na janela nativa.
- O controle global por gestos exige Windows e o extra `requirements-gestos.txt`; a precisão varia com luz, distância e webcam, e o clique acontece onde o cursor estiver (use o punho para pausar).
- Sem instalador assinado nem empacotamento: roda a partir do código.

## Licença

MIT. Veja [LICENSE](LICENSE).
