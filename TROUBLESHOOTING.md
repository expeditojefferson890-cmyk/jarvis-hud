# Solucao de problemas

## A HUD abre, mas nao ouve

1. Rode `python doctor.py` e veja a linha do microfone.
2. Confira o mudo fisico e a permissao de microfone do Windows.
3. Rode `ffmpeg -list_devices true -f dshow -i dummy` e veja se o dispositivo
   aparece como `(audio)`.
4. Se o indice mudou, o `jarvis/audio.py` escolhe pelo nome; ajuste os nomes
   preferidos se necessario.
5. O modo padrao exige a palavra "Jarvis". Clique em MIC para o modo continuo.

## Nao ha audio na resposta

1. Confira `ffmpeg -version`.
2. Veja `logs/hud.log` nas linhas `[TTS]`.
3. Sem internet, o edge-tts falha; a voz local do Windows e o reserva.
4. Verifique se o volume do sistema nao esta mudo.

## O Gmail parou de funcionar

1. Rode `python doctor.py`.
2. Se o token estiver ausente ou invalido:
   `python "meu_projeto_ia 02/autorizar_gmail.py"`.
3. Se o app estiver em modo "Testing" no Google Cloud, o refresh token expira
   em sete dias; reautorize ou publique o app.
4. Erro 403: confira se a Gmail API esta ativa e se os escopos foram aceitos.
5. Erro 429: cota temporaria; aguarde e tente de novo.

## Gemini, Groq ou OpenRouter falhando

1. `python doctor.py` mostra quais chaves existem, sem exibir valores.
2. Cota gratuita pode estourar; o J.A.R.V.I.S. cai para o proximo provedor.
3. Se todos falharem, a resposta sera de indisponibilidade, nao uma invencao.

## A janela fica em branco

1. Confira se o WebView2 esta instalado.
2. Veja `logs/hud.log` e o console do terminal.
3. Teste `python -m unittest discover -s tests -v`.
4. Rode `python doctor.py` para conferir Flask, pywebview e a porta.

## O autostart abre a coisa errada

O arquivo `Jarvis_Segundo_Plano.vbs` deve iniciar `hud_jarvis.py`. Se o Senhor
preferir o assistente de terminal, troque para `voz.py` conscientemente.

## Onde olhar

- `logs/hud.log`: log rotativo da HUD.
- `memoria.db`: ultimas falas (SQLite).
- `hud_cache.json`: cache de respostas.
- `hud_audio/`: MP3 temporarios.
- `python -m unittest discover -s tests -v`: suite de testes.
- `python doctor.py`: diagnostico rapido.
