// Token local da sessao: toda escrita exige este cabecalho (impede CSRF de outro site).
const JARVIS_TOKEN=(document.querySelector('meta[name="jarvis-token"]')||{}).content||'';
const fetchOriginal=window.fetch.bind(window);
window.fetch=(entrada,opcoes)=>{
  const cfg=Object.assign({},opcoes||{});
  cfg.headers=Object.assign({},cfg.headers||{});
  cfg.headers['X-Jarvis-Token']=JARVIS_TOKEN;
  return fetchOriginal(entrada,cfg);
};
const canvas=document.getElementById('reator'), g=canvas.getContext('2d');
const audio=new Audio(); audio.preload='auto';
let actx=null, analyser=null, dados=null, W=0,H=0,cx=0,cy=0,R=0,energia=0,freqData=null;

function redimensionar(){
  const r=canvas.getBoundingClientRect(), dpr=Math.min(2,window.devicePixelRatio||1);
  canvas.width=Math.max(1,Math.floor(r.width*dpr));
  canvas.height=Math.max(1,Math.floor(r.height*dpr));
  g.setTransform(dpr,0,0,dpr,0,0);
  W=r.width;H=r.height;cx=W/2;cy=H/2;R=Math.max(60,Math.min(W,H)*0.42);
}
window.addEventListener('resize',redimensionar); redimensionar();
setTimeout(redimensionar,80);
if(window.ResizeObserver){
  new ResizeObserver(redimensionar).observe(document.getElementById('reator_area')||canvas);
}

function garantirAudio(){
  if(!actx){
    actx=new (window.AudioContext||window.webkitAudioContext)();
    analyser=actx.createAnalyser();
    analyser.fftSize=256;
    analyser.smoothingTimeConstant=0.7;
    dados=new Uint8Array(analyser.frequencyBinCount);
    freqData=new Uint8Array(analyser.frequencyBinCount);
    const fonte=actx.createMediaElementSource(audio);
    fonte.connect(analyser); analyser.connect(actx.destination);
  }
  if(actx.state==='suspended') actx.resume();
}

function beep(freq=880,dur=0.05){
  try{
    if(!actx) return;
    const osc=actx.createOscillator(), ganho=actx.createGain();
    osc.type='square'; osc.frequency.value=freq;
    ganho.gain.value=0.018;
    osc.connect(ganho); ganho.connect(actx.destination);
    osc.start(); osc.stop(actx.currentTime+dur);
  }catch(e){}
}

// Cores aprimoradas: ciano neon e dourado arc
const CORES={STANDBY:[0,240,255,1],OUVINDO:[0,255,136,1],PROCESSANDO:[255,183,0,1],TRANSCREVENDO:[185,140,255,1],FALANDO:[235,255,255,1]};
const PONTOS=[];
for(let i=0;i<380;i++){
  const y=1-(i/379)*2, rr=Math.sqrt(Math.max(0,1-y*y)), th=i*2.399963;
  PONTOS.push([Math.cos(th)*rr,y,Math.sin(th)*rr]);
}
function cor(c,a){return 'rgba('+c[0]+','+c[1]+','+c[2]+','+a+')';}

function desenhar(ts){
  const t=ts/1000;
  const c=CORES.STANDBY;
  const cs=CORES[document.body.dataset.status]||c;
  g.clearRect(0,0,W,H);
  let vals=null;
  if(analyser && !audio.paused && !audio.ended){ analyser.getByteFrequencyData(dados); vals=dados; }
  let medio=0;
  if(vals){ for(let i=0;i<vals.length;i++) medio+=vals[i]; medio/=(vals.length*255); }
  const alvo=vals?medio:(0.16+0.05*Math.sin(t*1.4));
  energia+=(alvo-energia)*0.14;

  // Zoom por gesto (duas mãos afastando/aproximando)
  const zoomGesto = window.zoomGesto || 1;
  const Rzoom = R * zoomGesto;

  // Halo externo muito sutil
  const halo=g.createRadialGradient(cx,cy,Rzoom*0.2,cx,cy,Rzoom*1.5);
  halo.addColorStop(0,cor(c,0.055));
  halo.addColorStop(0.55,cor(c,0.018));
  halo.addColorStop(1,cor(c,0));
  g.fillStyle=halo;g.beginPath();g.arc(cx,cy,Rzoom*1.5,0,Math.PI*2);g.fill();

  // Anel de traços externo
  const marcas=120;
  for(let k=0;k<marcas;k++){
    const ang=(k/marcas)*Math.PI*2-t*0.05;
    const maior=k%10===0;
    const v=vals?vals[Math.floor(k*vals.length/marcas)]/255:0;
    const r0=Rzoom*1.06, r1=r0+(maior?10:5)+v*6;
    g.strokeStyle=cor(c,maior?0.42:0.14+v*0.4);
    g.lineWidth=maior?1.6:1;
    g.beginPath();
    g.moveTo(cx+Math.cos(ang)*r0,cy+Math.sin(ang)*r0);
    g.lineTo(cx+Math.cos(ang)*r1,cy+Math.sin(ang)*r1);
    g.stroke();
  }

  // Três arcos finos, cada um girando em ritmo próprio
  const arcos=[
    {r:0.92,ini:0.00,arco:1.15,vel:0.22,lw:2.2,a:0.55},
    {r:0.82,ini:2.30,arco:0.70,vel:-0.34,lw:1.4,a:0.32},
    {r:0.72,ini:4.10,arco:1.45,vel:0.12,lw:1.0,a:0.22},
  ];
  for(const a of arcos){
    g.strokeStyle=cor(c,a.a);g.lineWidth=a.lw;
    g.beginPath();
    g.arc(cx,cy,Rzoom*a.r,a.ini+t*a.vel,a.ini+t*a.vel+a.arco);
    g.stroke();
  }

  // Anel dourado discreto
  g.save();g.strokeStyle='rgba(255,196,107,.30)';g.lineWidth=1;
  g.setLineDash([Rzoom*0.010,Rzoom*0.035]);
  g.beginPath();g.arc(cx,cy,Rzoom*0.64,-t*0.18,-t*0.18+Math.PI*2);g.stroke();
  g.restore();g.setLineDash([]);

  // Esfera de partículas — reagem ao áudio e à fala
  const a=t*0.10, ca=Math.cos(a), sa=Math.sin(a);
  const falando = document.body.dataset.status === 'FALANDO';
  const pulsoFala = falando ? (0.5 + 0.5 * Math.sin(t * 8)) : 0;
  const intensidadeParticulas = 0.54 + energia * 0.18 + pulsoFala * 0.22;

  for(const p of PONTOS){
    const x=p[0]*ca-p[2]*sa;
    const z=p[0]*sa+p[2]*ca;
    const y=p[1]*Math.cos(0.32)-z*Math.sin(0.32);
    const z2=p[1]*Math.sin(0.32)+z*Math.cos(0.32);
    const esc=2.4/(2.4+z2);
    const sx=cx+x*Rzoom*intensidadeParticulas*esc, sy=cy+y*Rzoom*intensidadeParticulas*esc;
    const brilho=Math.max(0.08,(z2+1)/2);
    const alphaBase = falando ? 0.25 : 0.08;
    g.fillStyle=cor(c,alphaBase+brilho*0.55 + pulsoFala * 0.3);
    const lado=0.9+brilho*0.9 + pulsoFala * 0.6;
    g.fillRect(sx,sy,lado,lado);
  }

  // Núcleo — respira quando fala
  const respiraFala = falando ? (0.12 * Math.sin(t * 12)) : 0;
  const raio=Rzoom*0.155*(1+energia*0.30 + respiraFala);
  g.save();
  g.shadowBlur=34;g.shadowColor=cor(c,0.85);
  const grad=g.createRadialGradient(cx,cy,1,cx,cy,raio*2.4);
  grad.addColorStop(0,'rgba(255,255,255,.98)');
  grad.addColorStop(0.14,cor(c,0.95));
  grad.addColorStop(0.42,cor(c,0.30));
  grad.addColorStop(1,cor(c,0));
  g.fillStyle=grad;g.beginPath();g.arc(cx,cy,raio*2.4,0,Math.PI*2);g.fill();
  g.restore();

  // Anel do núcleo
  g.strokeStyle=cor(c,0.55);g.lineWidth=1.4;
  g.beginPath();g.arc(cx,cy,raio*1.7,0,Math.PI*2);g.stroke();

  // Arco curto com a cor do estado atual
  g.save();
  g.strokeStyle=cor(cs,0.85);g.lineWidth=2.4;
  g.shadowBlur=14;g.shadowColor=cor(cs,0.9);
  g.beginPath();g.arc(cx,cy,raio*2.15,-t*0.9,-t*0.9+Math.PI*0.55);g.stroke();
  g.restore();

  requestAnimationFrame(desenhar);
}

requestAnimationFrame(desenhar);

function postStatus(s){
  document.body.dataset.status=s;
  document.getElementById('status').textContent=s;
  document.getElementById('estado_texto').textContent=s;
  fetch('/api/status',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:s})}).catch(()=>{});
}
function logar(txt){
  const el=document.getElementById('log');
  el.innerHTML='<span>&gt;</span> '+txt+'<br>'+el.innerHTML;
}
async function telemetria(){
  try{
    const d=await (await fetch('/api/telemetria')).json();
    document.getElementById('hora').textContent=d.hora;
    document.getElementById('data').textContent=d.data;
    document.getElementById('cpu_val').textContent=d.cpu+'%';
    document.getElementById('ram_val').textContent=d.ram+'%';
    document.getElementById('disco_val').textContent=d.disco+'%';
    document.getElementById('cpu_bar').style.width=d.cpu+'%';
    document.getElementById('ram_bar').style.width=d.ram+'%';
    document.getElementById('disco_bar').style.width=d.disco+'%';
    const bat=document.getElementById('bateria_val');
    bat.textContent=d.bateria===null?'--':d.bateria+'%';
    document.getElementById('bateria_bar').style.width=(d.bateria||0)+'%';
    const sys=document.getElementById('sys_estado');
    if(sys){
      if(d.demo) sys.innerHTML='MODO: DEMONSTRAÇÃO<br>SEM CREDENCIAIS<br>SEM MICROFONE';
      else if(!d.mic_ativo) sys.textContent='OUVIDO: INDISPONIVEL';
      else if(d.mic_sem_sinal_seg>20) sys.textContent='MICROFONE SEM SINAL — VERIFIQUE O MUDO';
      else sys.textContent='MIC ATIVO · NIVEL '+Math.round(d.mic_nivel||0);
    }
    document.body.classList.toggle('demo', !!d.demo);
    const versao=document.getElementById('versao');
    if(versao && d.saude && d.saude.versao) versao.textContent=d.saude.versao;
    const modo=document.getElementById('modo_meta');
    if(modo) modo.textContent=d.demo?'Demonstração':'Local';
    const saude=document.getElementById('saude_sistema');
    if(saude){
      saude.classList.toggle('demo', !!d.demo);
      if(d.demo){
        saude.textContent='MODO DEMO · DADOS FICTÍCIOS';
        saude.classList.remove('alerta');
      }else if(d.saude && d.saude.ok){
        saude.textContent='SISTEMAS: OK · v'+d.saude.versao;
        saude.classList.remove('alerta');
      }else if(d.saude){
        saude.textContent='ATENCAO: '+(d.saude.falhas||[]).join(' · ');
        saude.classList.add('alerta');
      }
    }
    if(document.body.dataset.status!==d.status){
      document.body.dataset.status=d.status;
      document.getElementById('status').textContent=d.status;
      document.getElementById('estado_texto').textContent=d.status;
    }
  }catch(e){}
}
setInterval(telemetria,1000);telemetria();
async function clima(){
  try{
    const d=await (await fetch('/api/clima')).json();
    if(d.temperatura!==undefined && d.temperatura!==null)
      document.getElementById('temperatura').textContent=d.temperatura+' °C';
    if(d.condicao) document.getElementById('condicao').textContent=d.condicao;
    if(d.vento!==undefined) document.getElementById('vento').textContent='Vento '+d.vento+' km/h';
    if(d.umidade!==undefined) document.getElementById('umidade').textContent='Umidade '+d.umidade+'%';
  }catch(e){}
}
setInterval(clima,600000);clima();

let filaAudio=[], tocando=false, controleChat=null;

function limparFala(){
  if(controleChat) controleChat.abort();
  try{ speechSynthesis.cancel(); }catch(e){}
  try{ audio.pause(); audio.currentTime=0; }catch(e){}
  filaAudio=[]; tocando=false;
  fetch('/api/ouvido_livre',{method:'POST'}).catch(()=>{});
}
function bargeInLocal(){
  if(tocando || document.body.dataset.status==='FALANDO'){
    limparFala(); postStatus('OUVINDO');
    document.getElementById('legenda_usuario').textContent='Ouvindo...';
  }
}
window.bargeInLocal=bargeInLocal;
window.acordou=()=>{
  postStatus('OUVINDO'); garantirAudio(); beep(1180,0.06);
  document.getElementById('legenda_usuario').textContent='Ouvindo...';
};
window.mostrarStatus=(s)=>{ postStatus(s); };
window.enviarLocal=(texto)=>{ postStatus('OUVINDO'); enviar(texto); };
function marcarFalando(valor){
  ouvidoPythonFalando=valor;
  if(valor) fetch('/api/ouvido_ocupado',{method:'POST'}).catch(()=>{});
  else fetch('/api/ouvido_livre',{method:'POST'}).catch(()=>{});
}
let ouvidoPythonFalando=false;
window.marcarFalando=marcarFalando;
function finalizarFala(pausa){
  tocando=false;
  if(filaAudio.length){ tocarProximo(); return; }
  setTimeout(()=>{
    marcarFalando(false);
    postStatus(escutaContinua?'OUVINDO':'STANDBY');
  }, pausa===undefined?300:pausa);
}
function falarNavegador(texto){
  if(!('speechSynthesis' in window)){ finalizarFala(0); return; }
  const fala=new SpeechSynthesisUtterance(texto);
  fala.lang='pt-BR'; fala.rate=1.15; fala.pitch=0.95;
  let concluido=false;
  const encerrar=(pausa)=>{ if(concluido) return; concluido=true; clearTimeout(limite); finalizarFala(pausa); };
  const limite=setTimeout(()=>encerrar(0), 2500+texto.length*90);
  fala.onend=()=>encerrar(1000);
  fala.onerror=()=>encerrar(0);
  speechSynthesis.speak(fala);
}
function tocarProximo(){
  if(tocando || !filaAudio.length) return;
  tocando=true;
  const item=filaAudio.shift();
  postStatus('FALANDO'); marcarFalando(true);
  if(item.audio){
    try{
      audio.src=item.audio;
      const p=audio.play();
      if(p && p.catch) p.catch(()=>{ falarNavegador(item.texto); });
    }catch(e){ falarNavegador(item.texto); }
  }else{
    falarNavegador(item.texto);
  }
}
audio.addEventListener('ended',()=>finalizarFala(300));
audio.addEventListener('error',()=>finalizarFala(0));
window.pararAudioJarvis = function() {
  try {
    audio.pause();
    audio.currentTime = 0;
  } catch (e) {}
  filaAudio.length = 0;
  tocando = false;
  marcarFalando(false);
  postStatus('OUVINDO');
};


async function enviar(texto){
  const cmd=texto.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim();
  if(['texto completo','mostrar texto','ver texto completo','recolher texto'].includes(cmd)){
    alternarTexto(); return;
  }
  document.getElementById('legenda_usuario').textContent=texto;
  document.getElementById('legenda_jarvis').innerHTML='<b>Processando...</b>';
  postStatus('PROCESSANDO'); logar('Comando: '+texto);
  limparFala();
  controleChat=new AbortController();
  let completo='';
  try{
    const r=await fetch('/api/chat',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({texto}),
      signal:controleChat.signal,
    });
    if(!r.ok) throw new Error('Falha no núcleo.');
    const leitor=r.body.getReader(), decodificador=new TextDecoder();
    let buffer='';
    while(true){
      const {done,value}=await leitor.read();
      if(done) break;
      buffer+=decodificador.decode(value,{stream:true});
      let pos;
      while((pos=buffer.indexOf('\n'))>=0){
        const linha=buffer.slice(0,pos).trim(); buffer=buffer.slice(pos+1);
        if(!linha) continue;
        const ev=JSON.parse(linha);
        if(ev.tipo==='frase'){
          completo+=(completo?' ':'')+ev.texto;
          document.getElementById('legenda_jarvis').innerHTML='<b>'+completo+'</b>';
          if(ev.audio) filaAudio.push({texto:ev.texto,audio:ev.audio});
          tocarProximo();
        }else if(ev.tipo==='fim'){
          completo=ev.resposta||completo;
          document.getElementById('legenda_jarvis').innerHTML='<b>'+completo+'</b>';
          logar(ev.fonte?('via '+ev.fonte):'via Gemini');
        }else if(ev.tipo==='erro'){
          throw new Error(ev.mensagem||'Falha no Gemini.');
        }
      }
    }
  }catch(e){
    if(e.name==='AbortError') return;
    document.getElementById('legenda_jarvis').innerHTML='<b>'+e.message+'</b>';
    postStatus(escutaContinua?'OUVINDO':'STANDBY');
  }
}
document.getElementById('form').addEventListener('submit',(ev)=>{
  ev.preventDefault(); garantirAudio(); beep(760,0.04);
  const campo=document.getElementById('campo'), texto=campo.value.trim();
  if(!texto)return; campo.value=''; enviar(texto);
});
const mic=document.getElementById('mic'), contBtn=document.getElementById('continuo');
let escutaContinua=false;   // falso = modo wake word ("Jarvis"); verdadeiro = MIC contínuo

function aplicarModoContinuo(valor){
  escutaContinua=valor;
  mic.textContent=escutaContinua?'MIC ●':'MIC';
  mic.title=escutaContinua?'MIC contínuo ativo (clique para exigir a wake word)':'Modo wake word "Jarvis" (clique para MIC contínuo)';
  mic.classList.toggle('ativo',escutaContinua);
  contBtn.classList.toggle('ativo',escutaContinua);
  contBtn.textContent=escutaContinua?'CONTÍNUO ✔':'CONTÍNUO';
  logar(escutaContinua?'MIC contínuo: qualquer fala é transcrita.':'Modo wake word: diga "Jarvis".');
  postStatus('OUVINDO');
  fetch('/api/escuta',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ativo:true, continuo:escutaContinua})}).catch(()=>{});
}
function alternarEscuta(){
  garantirAudio();
  if(document.body.classList.contains('demo')){
    beep(520,0.05);
    logar('Microfone indisponível no modo demonstração.');
    return;
  }
  beep(1180,0.05);
  aplicarModoContinuo(!escutaContinua);
}
mic.addEventListener('click',alternarEscuta);
contBtn.addEventListener('click',alternarEscuta);
aplicarModoContinuo(false);
const botaoTexto=document.getElementById('txt');
function alternarTexto(){
  const aberto=document.body.classList.toggle('expandido');
  botaoTexto.textContent=aberto?'RECOLHER':'TEXTO';
  botaoTexto.classList.toggle('ativo',aberto);
}
botaoTexto.addEventListener('click',()=>{ beep(720,0.04); alternarTexto(); });
document.querySelectorAll('button.tatico').forEach(b=>{
  b.addEventListener('click',()=>{
    garantirAudio(); beep(980,0.05);
    const cmd=b.dataset.cmd;
    logar('PROTOCOLO: '+cmd);
    document.getElementById('campo').value=cmd;
    enviar(cmd);
  });
});
window.addEventListener('load',()=>{
  fetch('/api/escuta',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ativo:true, continuo:escutaContinua})}).catch(()=>{});
  postStatus('OUVINDO');
});
setInterval(async () => {
  try {
    const r = await fetch('/api/proximo_comando');
    const d = await r.json();
    if (d.texto) { garantirAudio(); enviar(d.texto); }
  } catch (e) {}
}, 300)
