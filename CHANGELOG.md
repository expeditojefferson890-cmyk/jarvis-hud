# Changelog

Todas as mudancas relevantes do J.A.R.V.I.S. ficam registradas aqui.
O formato segue, de forma simplificada, o Keep a Changelog.

## [1.3.0] - 2026-12-17

### Adicionado

- **Controle global do notebook por gestos**: novo módulo `jarvis/gestos_globais.py`
  roda em processo separado e continua funcionando com a HUD minimizada. Mão
  aberta/indicador movem o mouse do Windows, pinça clica e punho pausa; **Ctrl+Alt+Q**
  ou fechar a HUD encerram. Usa o mesmo `hand_landmarker.task`, OpenCV e MediaPipe
  em Python, com DPI awareness e log em `logs/gestos_globais.log`.
- Botão **NOTEBOOK: DESLIGADO/LIGADO** no cartão de gestos, com rota autenticada
  `GET/POST /api/gestos_globais`; a câmera é exclusiva entre a prévia da HUD e o
  controle global.
- `requirements-gestos.txt` com as versões fixadas de MediaPipe e OpenCV;
  `doctor.py` verifica os pacotes opcionais dos gestos globais.
- **Ouvido mais robusto**: filtro passa-alta de 70 Hz contra zumbido, ganho
  automático por RMS com teto de pico (sem amplificar silêncio), piso de ruído
  adaptativo para fala e barge-in, e normalização por RMS da frase antes do
  Whisper. `JARVIS_MIC` permite forçar um microfone pelo nome.
- **Gestos mais seguros** (HUD e controle global): punho é reconhecido antes da
  pinça para o polegar não disparar clique ao fechar a mão, a pinça só clica
  depois de três quadros seguidos, há um segundo de carência ao mostrar a mão
  e o gesto neutro não move mais o cursor. A câmera tenta abrir de novo por
  alguns segundos quando outro programa acabou de liberá-la.
- **Controle global mais rápido e em vários monitores**: a webcam é aberta pelo
  backend Media Foundation (MSMF), que leva o laço de ~14 para ~30 quadros por
  segundo, com queda para DirectShow se precisar; o cursor passa a percorrer a
  área virtual inteira (incluindo monitores à esquerda/acima, com coordenadas
  negativas), não só a tela primária.

### Alterado

- Versão do projeto para 1.3.0; captura da HUD atualizada com o novo botão.
- Testes sobem de 294 para 376, e a cobertura do projeto de 86% para 87%.

## [1.2.0] - 2026-12-14

### Adicionado

- **Controle por gestos** na HUD: o MediaPipe HandLandmarker roda no próprio
  navegador, sem enviar vídeo para fora e sem gravar nada. Mão aberta move o
  cursor, pinça clica, punho encerra e duas mãos dão zoom no reator. A câmera
  só abre no botão **ATIVAR CÂMERA** e é liberada ao desligar.
- Cartão *CONTROLE POR GESTOS* com prévia da câmera, esqueleto da mão, gesto
  atual, cliques e taxa de quadros.
- Permissão de câmera tratada no WebView2 da janela nativa (`PermissionRequested`),
  para os gestos funcionarem fora do navegador. Se o WebView2 não suportar, a HUD
  segue normal e avisa.
- Núcleo do reator reage à fala: partículas expandem e o centro pulsa no estado
  `FALANDO`, com zoom aplicado por gesto.
- `doctor.py` e a suíte agora verificam os arquivos dos gestos.
- Testes do ouvido local: caminhos de dependência ausente, FFmpeg e microfone
  ausentes, falha do openWakeWord, parada do worker de TTS e pontuação da wake
  word. Cobertura do projeto sobe de 82% para 86%; `audio.py` de 47% para 61%.

### Alterado

- Versão do projeto para 1.2.0.
- `README.md` documenta os gestos, a privacidade da câmera e atualiza os números
  de testes e cobertura.

## [1.1.0] - 2026-12-12

### Adicionado

- **Modo demonstração** (`python hud_jarvis.py --demo` ou `JARVIS_DEMO=1`):
  responde com dados fictícios sem chaves, sem rede e sem microfone. A HUD exibe
  o selo de sistemas simulados; útil para avaliação e portfólio.
- Licença MIT, substituindo a licença proprietária.
- `env.exemplo` com os nomes das variáveis, sem valores.
- `docs/COMO-GRAVAR.md` com roteiro de captura de tela e GIF.
- `docs/hud.png` com a captura da HUD em modo demonstração.
- README reescrito para portfólio: badges, diagrama em Mermaid, tabela de
  decisões de engenharia, modo demo e limitações honestas.
- `backup.py`: gera um `.zip` com código, documentação e testes, deixando de fora
  `.env`, credenciais OAuth, banco, cache, logs, áudio e histórico (salvo com
  `--com-historico`). Testado para não vazar segredos.
- `tarefas.ps1`: atalho único para lint, pyflakes, testes, cobertura, `doctor` e
  backup.
- `.pre-commit-config.yaml` com hooks locais de ruff, pyflakes e testes.
- CI agora roda `pip-audit` e cancela execuções antigas do mesmo branch.

### Alterado

- HUD redesenhada (MARK VIII): paleta ciano com acento dourado, tipografia
  embarcada (Orbitron, Rajdhani e Share Tech Mono), três colunas, cartões com
  cantos técnicos, relógio legível e reator mais limpo. Fontes agora são locais,
  sem depender do Google Fonts em tempo de execução.
- `litellm` removido (24 vulnerabilidades conhecidas e uso apenas como reserva).
  A reserva do OpenRouter passa a usar `urllib` direto, como o restante do
  projeto; `assistente_email.py` também deixou de depender dele.
- `requests` atualizado para 2.33.0, corrigindo duas vulnerabilidades.
- `waitress` fixado em 3.0.2.
- Cobertura mínima do projeto elevada de 55% para 80% (real: 82%).
- `MODELO_RESERVA` corrigido para `openrouter/free`.

### Testes

- Suite passou de 187 para **261 testes**, com cobertura de **82%** do pacote
  `jarvis/`. Novos testes para `backup`, `config`, `estado`, cache de memória,
  ferramentas, reserva do OpenRouter e modo demonstração.

## [1.0.0] - 2026-12-12

### Adicionado

- Pacote `jarvis/` com modulos separados: `config`, `texto`, `memoria`, `estado`,
  `ferramentas`, `cerebro`, `audio`, `saude` e `servidor`.
- Interface web em `jarvis/web/` (`index.html`, `style.css`, `app.js`).
- Autorizacao do Gmail por OAuth2 com a API oficial (`gerenciador_emails.py`).
- `autorizar_gmail.py` para a autorizacao inicial e renovacao do token.
- Endpoint `/api/saude` e painel de saude na HUD.
- `doctor.py` para diagnostico de ambiente, dependencias, FFmpeg e credenciais.
- CI no GitHub Actions com lint, pyflakes, testes e cobertura minima.
- Suite com 187 testes e cobertura de 73% do pacote `jarvis/` (audio, cerebro,
  clima, rotas, doctor, e-mails, memoria, noticias, saude e texto).
- `requirements-test.txt`, `pyproject.toml`, `.editorconfig`, `SECURITY.md`,
  `ARCHITECTURE.md`, `TROUBLESHOOTING.md` e `LICENSE`.
- Trava contra injeção de prompt: conteudo de e-mail/noticia e tratado como dado
  nao confiavel e nao autoriza ferramentas sozinho.

### Alterado

- `hud_jarvis.py` virou apenas o ponto de entrada da HUD.
- `ler_emails.py` e `assistente_email.py` usam o mesmo modulo de e-mail.
- Autostart passou a abrir a HUD (`hud_jarvis.py`), nao mais o `voz.py`.
- Console do Windows forca UTF-8 para nao quebrar com emoji em assuntos.

### Corrigido

- `PASTA_BASE` do pacote aponta para a raiz do projeto.
- IDs de e-mail tratados como texto (IDs do Gmail).
- URL da API da Groq e remocao de bloco morto no cerebro.
- Exibicao de remetente e assunto na ferramenta de e-mail por voz.

### Seguranca

- Token local `X-Jarvis-Token` em toda escrita da HUD.
- `.env`, `credentials.json` e `token.json` fora do Git.
- Permissao de leitura/edicao de `.env` negada ao agente.
