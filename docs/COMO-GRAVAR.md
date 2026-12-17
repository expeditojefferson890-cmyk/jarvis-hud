# Como gravar a demonstração

Dois arquivos são necessários para o README ficar completo:

| Arquivo | O que é | Onde salvar |
| --- | --- | --- |
| `hud.png` | Captura de tela da HUD aberta, nítida | `docs/hud.png` |
| `demo.gif` | Animação curta de uma conversa | `docs/demo.gif` |

Enquanto o seu GIF não substituir o arquivo, o `docs/demo.gif` atual é um
rascunho gerado automaticamente a partir do modo demonstração. Ele serve para
o README não ficar com imagem quebrada; a sua gravação tende a ficar melhor.

## Antes de gravar

1. Abra o modo demonstração: `python hud_jarvis.py --demo`.
2. Feche notificações do Windows e abas com dados pessoais.
3. Use o modo demo. Ele não mostra e-mail real, chave nem microfone.
4. Deixe a janela maximizada. Se possível, oculte a barra de tarefas.

## Captura de tela (`hud.png`)

- Resolução: 1600x900 ou maior, formato PNG.
- Momento: HUD em repouso, com o reator visível e o painel de sistemas legível.
- Sem cursor em cima de texto importante.

## GIF (`demo.gif`)

- Duração: 20 a 30 segundos. Mais que isso ninguém assiste.
- Resolução: 1280x720 é suficiente. Largura final de 1000 a 1200 pixels.
- Taxa: 12 a 15 quadros por segundo. Tente ficar abaixo de 10 MB.
- Áudio: não precisa. O GIF é mudo de qualquer forma.

### Roteiro sugerido

1. Mostre a HUD por dois segundos, com o reator girando.
2. Digite ou clique em **STATUS DO SISTEMA** e mostre a resposta.
3. Pergunte **"quem é você"** e mostre a resposta em streaming.
4. Peça **"leia meus e-mails"** e mostre a resposta fictícia.
5. Se quiser, ligue **ATIVAR CÂMERA** e mova a mão: o cursor dourado e o
   reator com zoom aparecem sem revelar e-mail nem chave. O botão
   **NOTEBOOK** controla o mouse fora da HUD, mas na gravação prefira a prévia
   interna para não capturar o cursor do sistema fora da janela.
6. Termine no painel de sistemas, com o selo de demonstração visível.

> Na gravação dos gestos, use luz de frente e mantenha a mão a uns 60 cm da
> câmera. Se a prévia mostrar a mão bem desenhada, a captura fica convincente;
> se estiver escura, o GIF perde o efeito.

## Ferramentas

- **Xbox Game Bar** (`Win + G`): grava MP4. Depois converta para GIF.
- **ScreenToGif**: gratuito, grava direto em GIF e permite cortar quadros.
- **FFmpeg**, se já estiver instalado:

```powershell
ffmpeg -i gravacao.mp4 -vf "fps=12,scale=1100:-1:flags=lanczos" -loop 0 docs/demo.gif
```

## Checklist final

- [ ] `docs/hud.png` existe e abre sem erro.
- [ ] `docs/demo.gif` existe, tem menos de 10 MB e mostra a conversa.
- [ ] Nenhum e-mail real, chave, token ou caminho pessoal aparece.
- [ ] O selo "SISTEMAS SIMULADOS" está visível em algum momento.
- [ ] O README abre no GitHub com as duas imagens carregadas.
