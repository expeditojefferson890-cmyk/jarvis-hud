// Controle por gestos: MediaPipe HandLandmarker rodando dentro da HUD.
// A câmera só é aberta quando o senhor pede. Nada sai desta máquina.

import { FilesetResolver, HandLandmarker } from "/static/gestos/vision_bundle.mjs";

const CONEXOES = [
  [0, 1], [1, 2], [2, 3], [3, 4],
  [0, 5], [5, 6], [6, 7], [7, 8],
  [5, 9], [9, 10], [10, 11], [11, 12],
  [9, 13], [13, 14], [14, 15], [15, 16],
  [13, 17], [17, 18], [18, 19], [19, 20],
  [0, 17],
];

const video = document.getElementById("gestos_video");
const overlay = document.getElementById("gestos_overlay");
const aviso = document.getElementById("gestos_aviso");
const status = document.getElementById("gestos_status");
const campoMaos = document.getElementById("gestos_maos");
const campoGesto = document.getElementById("gestos_gesto");
const campoCliques = document.getElementById("gestos_cliques");
const campoFps = document.getElementById("gestos_fps");
const botao = document.getElementById("gestos_botao");
const botaoGlobal = document.getElementById("gestos_globais_botao");
const cursor = document.getElementById("cursor_gesto");
const ponto = document.getElementById("gestos_ponto");

const tela = overlay.getContext("2d");
let landmarker = null;
let promessaModelo = null;
let stream = null;
let ativo = false;
let lacoAtual = 0;
let ultimoTempoVideo = -1;
let pincaAnterior = false;
let framesPinca = 0;
let ultimoClique = 0;
let alvoAnterior = null;
let totalCliques = 0;
let deteccoes = 0;
let inicioFps = 0;
let fps = 0;
let suave = { x: 0.5, y: 0.5 };
let temMao = false;
let globalAtivo = false;
let alterandoGlobal = false;

function distancia(a, b) {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

function centroPalma(pontos) {
  const ids = [0, 5, 9, 13, 17];
  let x = 0;
  let y = 0;
  for (const id of ids) {
    x += pontos[id].x;
    y += pontos[id].y;
  }
  return { x: x / ids.length, y: y / ids.length };
}

// Função pura, testável sem câmera: recebe os 21 pontos e devolve o gesto.
export function classificar(pontos) {
  if (!pontos || pontos.length < 21) return "neutro";
  const pulso = pontos[0];
  const palma = centroPalma(pontos);
  const escala = Math.max(0.001, distancia(pontos[0], pontos[9]));

  // Punho antes da pinça: ao fechar a mão o polegar passa perto do indicador
  // e, sem essa ordem, o fechamento viraria um clique acidental.
  const fechados = [8, 12, 16, 20].filter(
    (id) => distancia(pontos[id], palma) < escala * 0.85
  ).length;
  if (fechados >= 4) return "punho";

  if (distancia(pontos[4], pontos[8]) < escala * 0.45) return "pinça";

  const dedos = [
    [8, 6],
    [12, 10],
    [16, 14],
    [20, 18],
  ];
  let estendidos = 0;
  for (const [ponta, meio] of dedos) {
    if (distancia(pontos[ponta], pulso) > distancia(pontos[meio], pulso) * 1.12) {
      estendidos += 1;
    }
  }
  const indicador = distancia(pontos[8], pulso) > distancia(pontos[6], pulso) * 1.12;

  if (estendidos >= 3) return "aberta";
  if (estendidos === 1 && indicador) return "apontando";
  return "neutro";
}

function posicaoGesto(pontos, gesto) {
  const alvo = gesto === "pinça" || gesto === "punho" ? centroPalma(pontos) : pontos[8];
  return { x: 1 - alvo.x, y: alvo.y };
}

function atualizarCursor(pontos, gesto) {
  const alvo = posicaoGesto(pontos, gesto);
  suave.x += (alvo.x - suave.x) * 0.42;
  suave.y += (alvo.y - suave.y) * 0.42;
  const largura = window.innerWidth;
  const altura = window.innerHeight;
  const x = Math.min(largura - 6, Math.max(6, suave.x * largura));
  const y = Math.min(altura - 6, Math.max(6, suave.y * altura));
  cursor.style.left = x + "px";
  cursor.style.top = y + "px";
  cursor.hidden = false;
  cursor.classList.toggle("pinca", gesto === "pinça");
  cursor.classList.toggle("punho", gesto === "punho");
  return { x, y };
}

function marcarAlvo(x, y) {
  const alvo = document.elementFromPoint(x, y);
  if (alvo === alvoAnterior) return;
  if (alvoAnterior) alvoAnterior.classList.remove("gesto-alvo");
  alvoAnterior = alvo;
  if (alvo && alvo !== document.documentElement && alvo !== document.body) {
    alvo.classList.add("gesto-alvo");
  }
}

function clicar(x, y) {
  const alvo = document.elementFromPoint(x, y);
  if (!alvo) return;
  alvo.dispatchEvent(
    new MouseEvent("click", {
      bubbles: true,
      cancelable: true,
      view: window,
      clientX: x,
      clientY: y,
    })
  );
  totalCliques += 1;
  campoCliques.textContent = String(totalCliques);
}

function desenharMao(pontos) {
  const largura = overlay.width;
  const altura = overlay.height;
  tela.clearRect(0, 0, largura, altura);
  if (!pontos) return;
  tela.lineWidth = Math.max(1.4, largura / 400);
  tela.strokeStyle = "rgba(255,196,107,.85)";
  tela.shadowColor = "rgba(255,196,107,.7)";
  tela.shadowBlur = 8;
  for (const [a, b] of CONEXOES) {
    tela.beginPath();
    tela.moveTo(pontos[a].x * largura, pontos[a].y * altura);
    tela.lineTo(pontos[b].x * largura, pontos[b].y * altura);
    tela.stroke();
  }
  tela.shadowBlur = 0;
  for (const pontoMao of pontos) {
    tela.beginPath();
    tela.fillStyle = "rgba(244,253,255,.95)";
    tela.arc(pontoMao.x * largura, pontoMao.y * altura, Math.max(2, largura / 260), 0, Math.PI * 2);
    tela.fill();
  }
}

function atualizarPainel(resultado, agora) {
  const maos = resultado.landmarks || [];
  campoMaos.textContent = String(maos.length);
  temMao = maos.length > 0;
  deteccoes += 1;
  if (!inicioFps) inicioFps = agora;
  if (agora - inicioFps > 1000) {
    fps = Math.round((deteccoes * 1000) / (agora - inicioFps));
    campoFps.textContent = fps + " fps";
    deteccoes = 0;
    inicioFps = agora;
  }

  if (!maos.length) {
    status.textContent = "CÂMERA ATIVA · MOSTRE A MÃO";
    campoGesto.textContent = "—";
    cursor.hidden = true;
    pincaAnterior = false;
    framesPinca = 0;
    window.zoomGesto = 1;
    if (alvoAnterior) {
      alvoAnterior.classList.remove("gesto-alvo");
      alvoAnterior = null;
    }
    desenharMao(null);
    return;
  }

  const gesto = classificar(maos[0]);
  framesPinca = gesto === "pinça" ? framesPinca + 1 : 0;
  campoGesto.textContent = gesto.toUpperCase();
  status.textContent = "MÃO DETECTADA · " + gesto.toUpperCase();
  desenharMao(maos[0]);

  if (maos.length >= 2) {
    const a = centroPalma(maos[0]);
    const b = centroPalma(maos[1]);
    const separacao = Math.hypot(a.x - b.x, a.y - b.y);
    window.zoomGesto = Math.min(1.85, Math.max(0.72, 0.35 + separacao * 1.9));
  } else {
    window.zoomGesto = 1;
  }

  // Punho para tudo: esconde o cursor e nao clica. Neutro tambem nao move,
  // para a mao relaxada nao puxar o cursor para cima do punho.
  if (gesto === "punho" || gesto === "neutro") {
    cursor.hidden = true;
    pincaAnterior = false;
    if (alvoAnterior) {
      alvoAnterior.classList.remove("gesto-alvo");
      alvoAnterior = null;
    }
    return;
  }

  const posicao = atualizarCursor(maos[0], gesto);
  marcarAlvo(posicao.x, posicao.y);

  // Pinça confirmada por 3 quadros seguidos evita clique ao fechar a mao.
  const pinca = gesto === "pinça" && framesPinca >= 3;
  if (pinca && !pincaAnterior && agora - ultimoClique > 450) {
    ultimoClique = agora;
    clicar(posicao.x, posicao.y);
  }
  pincaAnterior = pinca;
}

function laco() {
  if (!ativo) return;
  lacoAtual = requestAnimationFrame(laco);
  if (!landmarker || video.readyState < 2) return;
  const agora = performance.now();
  if (video.currentTime === ultimoTempoVideo) return;
  ultimoTempoVideo = video.currentTime;
  try {
    const resultado = landmarker.detectForVideo(video, agora);
    atualizarPainel(resultado, agora);
  } catch (erro) {
    console.error("Falha ao processar o vídeo.", erro);
  }
}

function tamanhoOverlay() {
  if (!video.videoWidth) return;
  overlay.width = video.videoWidth;
  overlay.height = video.videoHeight;
}

async function carregarModelo() {
  if (!promessaModelo) {
    promessaModelo = (async () => {
      const vision = await FilesetResolver.forVisionTasks("/static/gestos/wasm");
      const criar = (delegate) =>
        HandLandmarker.createFromOptions(vision, {
          baseOptions: {
            modelAssetPath: "/static/gestos/hand_landmarker.task",
            delegate,
          },
          runningMode: "VIDEO",
          numHands: 2,
          minHandDetectionConfidence: 0.6,
          minHandPresenceConfidence: 0.5,
          minTrackingConfidence: 0.5,
        });
      try {
        return await criar("GPU");
      } catch (erro) {
        console.warn("GPU indisponível para os gestos; usando CPU.", erro);
        return await criar("CPU");
      }
    })();
  }
  return promessaModelo;
}

function pintarBotaoGlobal(erro) {
  if (!botaoGlobal) return;
  botaoGlobal.textContent = globalAtivo ? "NOTEBOOK: LIGADO" : "NOTEBOOK: DESLIGADO";
  botaoGlobal.classList.toggle("ligado", globalAtivo);
  botaoGlobal.setAttribute("aria-pressed", globalAtivo ? "true" : "false");
  botaoGlobal.title =
    erro ||
    (globalAtivo
      ? "Controle global ligado: pinça clica, punho pausa. Pare com Ctrl+Alt+Q ou clique aqui."
      : "Controla o mouse do notebook pela câmera, mesmo com o JARVIS minimizado.");
}

function avisarGlobal(texto) {
  if (typeof window.logar === "function") {
    window.logar("Gestos globais: " + texto);
  }
  console.warn("Gestos globais:", texto);
}

async function atualizarGlobais() {
  if (!botaoGlobal || alterandoGlobal) return;
  try {
    const r = await fetch("/api/gestos_globais");
    if (!r.ok) return;
    const d = await r.json();
    globalAtivo = !!d.ativo;
    pintarBotaoGlobal();
  } catch (erro) {}
}

async function definirGlobais(ativoDesejado) {
  if (!botaoGlobal || alterandoGlobal) return false;
  alterandoGlobal = true;
  botaoGlobal.disabled = true;
  try {
    const r = await fetch("/api/gestos_globais", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ativo: ativoDesejado }),
    });
    const d = await r.json();
    globalAtivo = !!d.ativo;
    pintarBotaoGlobal(d.erro);
    if (d.erro) {
      avisarGlobal(d.erro);
    } else {
      avisarGlobal(globalAtivo ? "controle do notebook ligado" : "controle do notebook desligado");
    }
    return !d.erro;
  } catch (erro) {
    avisarGlobal("falha ao falar com o servidor");
    return false;
  } finally {
    alterandoGlobal = false;
    if (botaoGlobal) botaoGlobal.disabled = false;
  }
}

async function alternarGlobais() {
  if (!globalAtivo) {
    if (ativo) parar();
    await definirGlobais(true);
  } else {
    await definirGlobais(false);
  }
}

async function iniciar() {
  if (ativo) return;
  if (globalAtivo) await definirGlobais(false);
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    aviso.hidden = false;
    aviso.textContent = "ESTA JANELA NÃO LIBEROU A CÂMERA · ABRA A HUD NO EDGE";
    status.textContent = "CÂMERA INDISPONÍVEL";
    return;
  }
  botao.disabled = true;
  aviso.hidden = false;
  aviso.textContent = "PEDINDO PERMISSÃO DA CÂMERA...";
  status.textContent = "PEDINDO CÂMERA";
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: "user" },
      audio: false,
    });
    video.srcObject = stream;
    await video.play();
    tamanhoOverlay();
    aviso.textContent = "CARREGANDO MODELO DE MÃOS...";
    status.textContent = "CARREGANDO MODELO";
    landmarker = await carregarModelo();
    ativo = true;
    ultimoTempoVideo = -1;
    inicioFps = 0;
    deteccoes = 0;
    aviso.hidden = true;
    botao.textContent = "DESLIGAR CÂMERA";
    botao.classList.add("ligado");
    if (ponto) ponto.classList.add("ligado");
    status.textContent = "CÂMERA ATIVA · MOSTRE A MÃO";
    laco();
  } catch (erro) {
    console.error("Câmera de gestos indisponível.", erro);
    parar();
    aviso.hidden = false;
    aviso.textContent =
      erro && erro.name === "NotAllowedError"
        ? "PERMISSÃO NEGADA · LIBERE A CÂMERA NAS CONFIGURAÇÕES"
        : "CÂMERA INDISPONÍVEL · VERIFIQUE SE OUTRO PROGRAMA ESTÁ USANDO";
    status.textContent = "CÂMERA INDISPONÍVEL";
  } finally {
    botao.disabled = false;
  }
}

function parar() {
  ativo = false;
  if (lacoAtual) cancelAnimationFrame(lacoAtual);
  lacoAtual = 0;
  if (stream) {
    for (const trilha of stream.getTracks()) trilha.stop();
    stream = null;
  }
  video.srcObject = null;
  cursor.hidden = true;
  if (alvoAnterior) {
    alvoAnterior.classList.remove("gesto-alvo");
    alvoAnterior = null;
  }
  tela.clearRect(0, 0, overlay.width, overlay.height);
  campoMaos.textContent = "0";
  campoGesto.textContent = "—";
  campoFps.textContent = "0 fps";
  window.zoomGesto = 1;
  pincaAnterior = false;
  botao.textContent = "ATIVAR CÂMERA";
  botao.classList.remove("ligado");
  if (ponto) ponto.classList.remove("ligado");
  aviso.hidden = false;
  aviso.textContent = "CÂMERA DESLIGADA";
  status.textContent = "CÂMERA DESLIGADA";
}

if (botao) {
  botao.addEventListener("click", () => {
    if (ativo) parar();
    else iniciar();
  });
}

if (botaoGlobal) {
  botaoGlobal.addEventListener("click", alternarGlobais);
  pintarBotaoGlobal();
  atualizarGlobais();
  setInterval(atualizarGlobais, 2500);
}

video.addEventListener("loadedmetadata", tamanhoOverlay);
window.addEventListener("beforeunload", parar);

window.JarvisGestos = {
  classificar,
  centroPalma,
  posicaoGesto,
  estado: () => ({
    ativo,
    temMao,
    fps,
    cliques: totalCliques,
    zoom: window.zoomGesto || 1,
    global: globalAtivo,
  }),
  parar,
};
