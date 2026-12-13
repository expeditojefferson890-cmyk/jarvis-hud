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
  const r=canvas.getBoundingClientRect(), dpr=window.devicePixelRatio||1;
  canvas.width=Math.max(1,Math.floor(r.width*dpr));
  canvas.height=Math.max(1,Math.floor(r.height*dpr));
  g.setTransform(dpr,0,0,dpr,0,0);
  W=r.width;H=r.height;cx=W/2;cy=H/2;R=Math.min(W,H)*0.33;
}
window.addEventListener('resize',redimensionar); redimensionar();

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

// --- Novo: equalizador de ondas douradas ---
function desenharEqualizadorOuro(energia){
  const graus = 8;
  const anguloBase = Math.PI / 18;
  for(let i=0; i<graus; i++){
    const ang = i * anguloBase;
    const brilho = Math.min(1, (energia + 0.1) * 0.6);
    const largura = 3 + brilho * 5;
    const altura = 8 + brilho * 12;
    const x = cx + Math.cos(ang) * (R * 0.7);
    const y = cy + Math.sin(ang) * (R * 0.7);
    g.strokeStyle = `rgba(255,215,0,${0.4 + brilho * 0.6})`;
    g.lineWidth = 2;
    g.beginPath();
    g.moveTo(x - largura/2, y - altura/2);
    g.lineTo(x + largura/2, y - altura/2);
    g.stroke();
  }
}

function desenharArcosSegmentados(t){
  const status = document.body.dataset.status || 'STANDBY';
  const cores = {STANDBY:[0,240,255], OUVINDO:[0,255,136], PROCESSANDO:[255,183,0], TRANSCREVENDO:[185,140,255], FALANDO:[235,255,255]};
  const c = cores[status] || cores.STANDBY;
  const gold = [255, 215, 0];
  
  // Arco externo ciano neon
  g.strokeStyle = `rgba(${c[0]},${c[1]},${c[2]},0.7)`;
  g.lineWidth = 3;
  g.beginPath();
  g.arc(cx, cy, R * 0.92, 0, Math.PI * 2);
  g.stroke();
  
  // Arcos segmentados internos dourados
  const segmentos = 8;
  for (let s = 0; s < segmentos; s++) {
    const angInicial = (s / segmentos) * Math.PI * 2 - t * 0.15;
    const angFinal = ((s + 1) / segmentos) * Math.PI * 2 - t * 0.15;
    const progresso = Math.sin(t * 2 + s) * 0.3 + 0.7; // pulsação
    
    g.strokeStyle = `rgba(${gold[0]},${gold[1]},${gold[2]}, ${0.4 + progresso * 0.4})`;
    g.lineWidth = 2 + progresso * 1.5;
    g.beginPath();
    g.arc(cx, cy, R * (0.5 + s * 0.08), angInicial, angFinal);
    g.stroke();
    
    // Detalhes menores no arco dourado
    for (let d = 0; d < 4; d++) {
      const desloc = (d + 1) * (Math.PI / 8);
      const x1 = cx + Math.cos(angInicial + desloc) * R * 0.5;
      const y1 = cy + Math.sin(angInicial + desloc) * R * 0.5;
      const x2 = cx + Math.cos(angFinal - desloc) * R * 0.5;
      const y2 = cy + Math.sin(angFinal - desloc) * R * 0.5;
      g.strokeStyle = `rgba(${gold[0]},${gold[1]},${gold[2]}, 0.3)`;
      g.lineWidth = 1;
      g.beginPath();
      g.moveTo(x1, y1);
      g.lineTo(x2, y2);
      g.stroke();
    }
  }
}

function desenhar(ts){
  const t=ts/1000;
  const c=CORES[document.body.dataset.status]||CORES.STANDBY;
  g.clearRect(0,0,W,H);
  let vals=null;
  if(analyser && !audio.paused && !audio.ended){ analyser.getByteFrequencyData(dados); vals=dados; }
  let medio=0;
  if(vals){ for(let i=0;i<vals.length;i++) medio+=vals[i]; medio/=(vals.length*255); }
  const alvo=vals?medio:(0.16+0.05*Math.sin(t*1.4));
  energia+=(alvo-energia)*0.14;

  // Eixo cruzado
  g.strokeStyle=cor(c,0.06);g.lineWidth=1;
  g.beginPath();g.moveTo(cx-R*1.7,cy);g.lineTo(cx+R*1.7,cy);
  g.moveTo(cx,cy-R*1.7);g.lineTo(cx,cy+R*1.7);g.stroke();

  const N=96;
  for(let k=0;k<N;k++){
    const ang=(k/N)*Math.PI*2-t*0.09;
    const v=vals?vals[Math.floor(k*vals.length/N)]/255:(0.12+0.07*Math.sin(t*2.1+k*0.33));
    const r0=R*0.98, len=7+v*R*(0.45+energia*0.4);
    g.strokeStyle=cor(c,0.18+v*0.8);g.lineWidth=2;
    g.beginPath();
    g.moveTo(cx+Math.cos(ang)*r0,cy+Math.sin(ang)*r0);
    g.lineTo(cx+Math.cos(ang)*(r0+len),cy+Math.sin(ang)*(r0+len));
    g.stroke();
  }

  for(let i=0;i<4;i++){
    const rr=R*(0.58+i*0.12), dir=i%2?-1:1, ini=t*(0.28+i*0.13)*dir;
    g.strokeStyle=cor(c,0.55-i*0.09);g.lineWidth=1.6;
    g.beginPath();g.arc(cx,cy,rr,ini,ini+Math.PI*(0.75+i*0.16));g.stroke();
    for(let k=0;k<24;k++){
      const a=k*Math.PI/12, l=k%6===0?9:4;
      g.strokeStyle=cor(c,k%6===0?0.5:0.18);g.lineWidth=1;
      g.beginPath();
      g.moveTo(cx+Math.cos(a)*rr,cy+Math.sin(a)*rr);
      g.lineTo(cx+Math.cos(a)*(rr+l),cy+Math.sin(a)*(rr+l));
      g.stroke();
    }
  }

  // Arcos grossos segmentados: ciano e dourado com brilho
  g.save();
  g.shadowBlur=20;
  for(let i=0;i<2;i++){
    g.shadowColor=i?'#ff9d00':'#00f0ff';
    g.strokeStyle=i?'rgba(255,157,0,0.92)':'rgba(0,240,255,0.95)';
    g.lineWidth=6;
    g.setLineDash([R*0.17,R*0.07]);
    const ini=t*(i?-0.34:0.30);
    g.beginPath();g.arc(cx,cy,R*(0.74+i*0.15),ini,ini+Math.PI*1.3);g.stroke();
  }
  g.restore();
  g.setLineDash([]);

  // Quatro equalizadores dourados nos pontos cardeais
  const cardeais=[[0,-1],[1,0],[0,1],[-1,0]];
  g.save();g.shadowBlur=20;g.shadowColor='#ff9d00';g.fillStyle='rgba(255,157,0,0.92)';
  for(let j=0;j<4;j++){
    const ux=cardeais[j][0], uy=cardeais[j][1];
    const bx=cx+ux*R*1.16, by=cy+uy*R*1.16;
    for(let k=-3;k<=3;k++){
      const indice=Math.abs(k*5+20)%Math.max(1,vals?vals.length:1);
      const amp=vals?vals[indice]/255:(0.32+0.24*Math.sin(t*3+k*0.55));
      const alt=4+amp*24;
      if(ux===0) g.fillRect(bx+k*5-1.5,by-alt/2,3,alt);
      else g.fillRect(bx-alt/2,by+k*5-1.5,alt,3);
    }
  }
  g.restore();

  // Grade radial sutil dentro do reator
  g.strokeStyle=cor(c,0.05);g.lineWidth=1;
  for(let i=0;i<12;i++){
    const ang=i*Math.PI/6+t*0.03;
    g.beginPath();
    g.moveTo(cx+Math.cos(ang)*R*0.24,cy+Math.sin(ang)*R*0.24);
    g.lineTo(cx+Math.cos(ang)*R*0.86,cy+Math.sin(ang)*R*0.86);
    g.stroke();
  }

  const a=t*0.28, ca=Math.cos(a), sa=Math.sin(a);
  for(const p of PONTOS){
    const x=p[0]*ca-p[2]*sa, z=p[0]*sa+p[2]*ca;
    const y=p[1]*Math.cos(0.35)-z*Math.sin(0.35), z2=p[1]*Math.sin(0.35)+z*Math.cos(0.35);
    const esc=2.6/(2.6+z2), sx=cx+x*R*0.46*esc, sy=cy+y*R*0.46*esc;
    const brilho=Math.max(0.12,(z2+1)/2);
    g.fillStyle=cor(c,0.12+brilho*0.55);
    g.fillRect(sx,sy,1.5+brilho,1.5+brilho);
  }

  const raio=R*0.30*(1+energia*0.25);
  g.save();g.shadowBlur=28;g.shadowColor=cor(c,0.9);
  const grad=g.createRadialGradient(cx,cy,1,cx,cy,raio);
  grad.addColorStop(0,'rgba(255,255,255,.95)');
  grad.addColorStop(0.18,cor(c,0.85));
  grad.addColorStop(0.55,cor(c,0.35));
  grad.addColorStop(1,cor(c,0));
  g.fillStyle=grad;g.beginPath();g.arc(cx,cy,raio,0,Math.PI*2);g.fill();
  g.restore();
  g.save();g.translate(cx,cy);g.rotate(-t*0.6);
  g.strokeStyle=cor(c,0.5);g.lineWidth=1.5;g.setLineDash([R*0.08,R*0.05]);
  g.beginPath();g.arc(0,0,R*0.22,0,Math.PI*2);g.stroke();g.restore();g.setLineDash([]);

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
      if(d.demo) sys.innerHTML='MODO: DEMONSTRACAO<br>SEM CREDENCIAIS<br>SEM MICROFONE';
      else if(!d.mic_ativo) sys.textContent='OUVIDO: INDISPONIVEL';
      else if(d.mic_sem_sinal_seg>20) sys.textContent='MICROFONE SEM SINAL — VERIFIQUE O MUDO';
      else sys.textContent='MIC ATIVO · NIVEL '+Math.round(d.mic_nivel||0);
    }
    const saude=document.getElementById('saude_sistema');
    if(saude){
      saude.classList.toggle('demo', !!d.demo);
      if(d.demo){
        saude.textContent='SISTEMAS SIMULADOS · DADOS FICTICIOS';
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
mic.addEventListener('click',()=>{
  garantirAudio(); beep(1180,0.05);
  aplicarModoContinuo(!escutaContinua);
});
contBtn.addEventListener('click',()=>{
  garantirAudio(); beep(1180,0.05);
  aplicarModoContinuo(!escutaContinua);
});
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
