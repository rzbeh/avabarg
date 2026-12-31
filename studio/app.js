import {decode,draw,wav,rate} from './audio.js';
const $=id=>document.getElementById(id);
const fa=n=>Number(n).toLocaleString('fa-IR',{maximumFractionDigits:1});
const clock=n=>[Math.floor(n/60),Math.floor(n%60)].map(x=>String(x||0).padStart(2,'0')).join(':');
const icons={
  mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 1 1-6 0z M5 11a7 7 0 0 0 14 0 M12 18v4 M9 22h6',
  arrow:'M5 19 19 5M6 5h13v13',file:'M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5',
  download:'M12 3v13m-5-5 5 5 5-5M4 16v5h16v-5', doc:'M6 3h9l4 4v14H6zM14 3v6h5M9 13h6m-6 4h4',
  play:'M6 3v18l14-9Z',pause:'M6 5h3v14H6zm9 0h3v14h-3z',stop:'M5 5h14v14H5z',
  close:'M5 5l14 14M5 19 19 5',sound:'M2 10v4m4-8v12m4-15v18m4-14v10m4-12v14m4-10v6'
};
function icon(el,k){
  el.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="'+(['play','pause','stop'].includes(k)?'currentColor':'none')+'"><path d="'+icons[k]+'"/></svg>';
}
document.querySelectorAll('i').forEach(el=>icon(el,el.dataset.icon));
const player=$('player'),preview=$('preview');
let side=0, samples=null, playback=[], reportUrl, stopCapture, request=null, generation=0;
function error(message=''){$('error').hidden=!message;$('error').textContent=message;}
function part(id){
  for (const k of ['idle','capture','review','working','done']) $(k).hidden=k!==id;
  $('compare').hidden=!['idle','done'].includes(id);
  if(id!=='idle') player.pause();
  document.body.classList.toggle('playing',id==='working'||id==='capture');
  if(id==='capture'||id==='working'){
    $('label').textContent=id==='capture'?'در حال ضبط':'بازخوانی';
    $('side').textContent=id==='capture'?'A':'B';
  }
  if(id==='review'){$('label').textContent='صدای تو';$('side').textContent='A';}
}
for(const [btn,id] of [['guide','how'],['privacy','policy']]){
  $(btn).onclick=()=>{$('how').hidden=id!=='how';$('policy').hidden=id!=='policy';$('info').showModal();};
}
$('close').onclick=()=>$('info').close();

function updateTrack(){
  const duration=player.duration||0;
  const t=duration ? player.currentTime/duration : 0;
  $('seek').value=Math.round(t*1000);
  $('counter').textContent=clock(player.currentTime)+' / '+clock(duration);
  draw($('wave'),playback[side]?.data,t);
}
function playState(){
  document.body.classList.toggle('playing',!player.paused||!preview.paused||!$('working').hidden||!$('capture').hidden);
  icon($('play').querySelector('i'),player.paused?'play':'pause');
  $('play').setAttribute('aria-label',player.paused?'پخش':'مکث');
}
for(const el of [player,preview])el.onplay=el.onpause=playState;
player.ontimeupdate=player.onloadedmetadata=updateTrack;
window.addEventListener('resize',updateTrack);
$('seek').oninput=e=>{if(player.duration)player.currentTime=player.duration*Number(e.target.value)/1000;};
$('play').onclick=async()=>{
  try{if(player.paused)await player.play();else player.pause();}
  catch{error('پخش ممکن نشد. دوباره تلاش کن.');}
};
function select(i,auto=false){
  if(!playback[i])return;
  side=i;player.pause();player.src=playback[i].url;
  $('original').setAttribute('aria-pressed',i===0);
  $('clone').setAttribute('aria-pressed',i===1);
  $('side').textContent=i?'B':'A';
  $('label').textContent=i?'بازخوانی':samples?'صدای تو':'صدای اصلی';
  updateTrack();
  if(auto)player.play().catch(()=>{});
}
$('original').onclick=()=>select(0,!player.paused);
$('clone').onclick=()=>select(1,!player.paused);
function clearPlayers(){
  player.pause();player.removeAttribute('src');player.load();
  playback.forEach(p=>URL.revokeObjectURL(p.url));
  playback=[];
  if(reportUrl)URL.revokeObjectURL(reportUrl);
  reportUrl=null;
}
function pair(a,b){
  clearPlayers();
  playback=[a,b].map(data=>({data,url:URL.createObjectURL(wav(data))}));
}
let example;
async function demo(){
  $('compareTitle').textContent='نمونه را بشنو';
  $('report').hidden=true;
  $('compare').hidden=true;
  try{
    example??=Promise.all([
      fetch('/prompt.pcm').then(r=>r.arrayBuffer()).then(b=>Float32Array.from(new Int16Array(b),x=>x/32768)),
      fetch('/studio/echo.pcm').then(r=>r.arrayBuffer()).then(b=>Float32Array.from(new Int16Array(b),x=>x/32768))
    ]);
    const [a,b]=await example;
    if(!$('idle').hidden){pair(a,b);$('compare').hidden=false;select(0);}
  }catch{example=null;}
}
demo();

function reset(){
  generation++;
  stopCapture?.(false);
  if(request){request.abort.abort();discard(request.token);request=null;}
  preview.pause();URL.revokeObjectURL(preview.src);preview.removeAttribute('src');preview.load();
  clearPlayers();samples=null;
  for(const id of ['transcript','heard','diff','sourceName','sourceText','summary'])$(id).textContent='';
  $('report').open=false;
  error();part('idle');demo();
}
document.querySelectorAll('[data-reset]').forEach(el=>el.onclick=reset);
async function review(blob,label){
  const ticket=++generation;
  error();
  try{
    const x=await decode(blob);
    if(ticket!==generation)return;
    samples=x;part('review');
    preview.src=URL.createObjectURL(wav(x));
    $('sourceName').textContent=label+' · '+fa(x.length/rate)+' ثانیه';
  }catch(e){if(ticket===generation){reset();error(e.message);}}
}
$('browse').onclick=()=>$('upload').click();
$('upload').onchange=e=>{const file=e.target.files[0];e.target.value='';if(file)review(file,file.name);};
$('record').onclick=async()=>{
  const ticket=++generation;error();player.pause();
  let stream,ctx,anim,interval;
  $('record').disabled=true;
  try{
    stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1}});
    if(ticket!==generation){stream.getTracks().forEach(t=>t.stop());return;}
    const recorder=new MediaRecorder(stream),chunks=[];
    ctx=new AudioContext();
    const analyser=ctx.createAnalyser();
    ctx.createMediaStreamSource(stream).connect(analyser);
    const buffer=new Float32Array(analyser.fftSize);
    const paint=()=>{analyser.getFloatTimeDomainData(buffer);draw($('scope'),buffer,1);anim=requestAnimationFrame(paint);};
    let keep=true;
    const close=()=>{
      clearInterval(interval);cancelAnimationFrame(anim);stream.getTracks().forEach(t=>t.stop());
      ctx.close().catch(()=>{});stopCapture=null;
    };
    stopCapture=save=>{keep=save;if(recorder.state==='recording')recorder.stop();};
    recorder.ondataavailable=e=>chunks.push(e.data);
    recorder.onstop=()=>{
      close();
      if(ticket===generation && keep)review(new Blob(chunks,{type:recorder.mimeType}),'ضبط تو');
    };
    recorder.start();part('capture');paint();$('time').textContent='00:00';
    const t0=performance.now();
    interval=setInterval(()=>{
      const sec=(performance.now()-t0)/1000;
      $('time').textContent=clock(sec);
      if(sec>=74.6)stopCapture?.(true);
    },120);
  }catch{
    stream?.getTracks().forEach(t=>t.stop());ctx?.close();
    error('میکروفون در دسترس نیست. دسترسی را بررسی کن یا فایل بده.');
  }finally{$('record').disabled=false;}
};
$('stop').onclick=()=>stopCapture?.(true);

function auth(token){return {Authorization:'Bearer '+token};}
function discard(token){
  return fetch('/v1/job',{method:'DELETE',headers:auth(token),keepalive:true}).catch(()=>{});
}
const messages={
  startup:'مدل گفتار آماده نشد. چند دقیقه دیگر دوباره امتحان کن.',
  full:'صف پر است. چند لحظه دیگر امتحان کن.', throttled:'در یک دقیقه چند درخواست فرستادی. کمی صبر کن.',
  speech:'گفتار واضحی تشخیص ندادم. در محیطی آرام دوباره ضبط کن.',
  inference:'امکان بازخوانی این جمله نبود. چند جملهٔ فارسی ساده‌تر را امتحان کن.',
  duration:'صدا باید بین ۲ و ۷۵ ثانیه باشد.',expired:'زمان نگهداری این برداشت تمام شد. دوباره امتحان کن.',
  worker_lost:'پردازش متوقف شد. دوباره تلاش کن.'
};
const stages={warming:'آماده‌سازی مدل روی سرور',queued:'در صف بازخوانی',transcribing:'دارم حرف‌هایت را می‌نویسم',phonetics:'آماده‌کردن تلفظ واژه‌ها',synthesizing:'در حال بازخوانی',checking:'مقایسهٔ دو برداشت'};
async function call(url,init,job){
  for(let attempt=0;attempt<3;attempt++){
    try{
      const r=await fetch(url,{...init,signal:job.abort.signal,headers:{...auth(job.token),...init.headers}});
      if(r.ok)return r;
      const detail=(await r.json().catch(()=>({}))).detail;
      if(r.status<500) throw new Error(messages[detail]||'درخواست پذیرفته نشد.');
    }catch(e){if(job.abort.signal.aborted||!(e instanceof TypeError))throw e;}
    await new Promise(r=>setTimeout(r,800*(attempt+1)));
  }
  throw Error('اتصال به سرور برقرار نشد. دوباره تلاش کن.');
}

async function run(mode){
  if(request || !samples)return;
  const job={token:Array.from(crypto.getRandomValues(new Uint8Array(32)),v=>v.toString(16).padStart(2,'0')).join(''),abort:new AbortController()};
  request=job;preview.pause();part('working');error();
  $('state').textContent='ارسال صدا';$('detail').textContent='این صفحه را باز نگه دار.';$('progress').value=0;
  try{
    await call('/v1/jobs/'+mode,{method:'POST',body:wav(samples),headers:{'Content-Type':'audio/wav','X-Voice-Consent':'granted'}},job);
    let status;
    while(request===job){
      status=await (await call('/v1/job',{},job)).json();
      if(request!==job)return;
      if(status.state==='failed')throw Error(messages[status.error]||'دوباره تلاش کن.');
      if(status.state==='done')break;
      $('state').textContent=stages[status.state];
      $('progress').value=status.progress;
      $('detail').textContent=status.state==='queued'?fa(status.ahead)+' برداشت در صف، پیش از تو. منتظر آزاد شدن پردازنده هستیم.':'پردازش صدا ممکن است چند دقیقه طول بکشد.';
      await new Promise(r=>setTimeout(r,1200));
    }
    if(request!==job)return;
    const response=await call('/v1/job/audio',{headers:{Accept:'application/octet-stream'}},job);
    const bytes=await response.arrayBuffer();
    if(!bytes.byteLength || bytes.byteLength%2)throw Error('صدای خروجی دریافت نشد. تنظیمات دانلود مرورگر را بررسی کن.');
    const data=Float32Array.from(new Int16Array(bytes),x=>x/32768);
    if(request!==job)return;
    pair(samples,data);
    reportUrl=URL.createObjectURL(new Blob([JSON.stringify(status,null,2)],{type:'application/json'}));
    $('save').href=reportUrl;$('download').href=playback[1].url;
    $('title').textContent=mode==='echo'?'این هم برداشت دوم':'داستان، با صدای تو';
    $('transcript').textContent=status.transcript;
    $('passage').hidden=mode==='passage';
    $('compareTitle').textContent='دو برداشت را مقایسه کن';
    $('report').hidden=false;
    const {words,edits,changes}=status.comparison;
    $('summary').textContent='مدت خروجی '+fa(status.output_s)+' ثانیه · '+fa(status.segments)+' بخش · '+fa(edits)+' تفاوت در '+fa(words)+' واژه';
    $('sourceText').textContent='متن بازخوانی‌شده — '+status.target;
    $('heard').textContent='تشخیص دوبارهٔ گفتار — '+(status.readback||'نامشخص');
    $('diff').textContent=changes.map(([a,b])=>(a||'∅')+' ← '+(b||'∅')).join('، ');
    part('done');select(1);
  }catch(e){
    if(request===job){
      if(mode==='echo')part('review');else {part('done');select(1);}
      error(e.message);
    }
  }finally{
    if(request===job)request=null;
    discard(job.token);
  }
}
$('submit').onclick=()=>run('echo');
$('passage').onclick=()=>run('passage');
window.addEventListener('pagehide',()=>{if(request)discard(request.token);});
