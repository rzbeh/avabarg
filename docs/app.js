import {normalize,dictionary} from './reading.js';
import {prepare,wav,draw,rate} from './sound.js';
const $=id=>document.getElementById(id);
const fa=n=>n.toLocaleString('fa-IR');
const icons={
  mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 1 1-6 0z M5 11a7 7 0 0 0 14 0 M12 18v4 M9 22h6',
  upload:'M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5',
  download:'M12 3v13m-5-5 5 5 5-5M4 16v5h16v-5',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2c-1 1-2 1-2 3m0 3h.01',
  code:'M7 6l-6 6 6 6m10-12 6 6-6 6m-3-15-4 18',
  sound:'M2 10v4m4-8v12m4-15v18m4-14v10m4-12v14m4-10v6',
  doc:'M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h4',
  trash:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15m-8 4v7m4-7v7',
  eye:'M2 12q10-16 20 0-10 16-20 0zM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  tune:'M3 7h4m5 0h9M3 17h9m5 0h4M12 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0m5 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0',
  shield:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5ZM8 12l3 3 5-6',
  play:'M6 3v18l14-9Z', pause:'M6 5h3v14H6zm9 0h3v14h-3z',stop:'M5 5h14v14H5z',
  close:'M5 5l14 14M5 19 19 5',link:'M6 6h12v12M18 6 5 19'
};
function icon(el,k) {
  el.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="'+(['play','pause'].includes(k)?'currentColor':'none')+'"><path d="'+icons[k]+'"/></svg>';
}
document.querySelectorAll('i').forEach(el=>icon(el,el.dataset.icon));
let sample=null, worker=null, names='', recorder=null, timer, busy=false, loading=false;
const repaint=()=>{draw($('art'));if(sample)draw($('wave'),sample);};
repaint();
window.addEventListener('resize',repaint);
const showError=message=>{ $('error').hidden=!message; $('error').textContent=message || ''; };
function update(){
  const s=$('text').value;
  let n=s.trim();
  try {n=normalize(s);}catch{}
  const words=n ? n.split(/\s+/).length : 0;
  $('estimate').textContent=fa(words)+' واژه  ·  حدود '+fa(Math.round(words/2.35))+' ثانیه';
}
$('text').oninput=update;
update();
$('clear').onclick=()=>{$('text').value='';update();$('text').focus();};
$('long').onclick=async ()=>{
  try {
    const r=await fetch('./passage.txt');
    if(!r.ok)throw Error();
    const passage=await r.text();
    if(!busy){$('text').value=passage;update();showError();}
  }catch{showError('دریافت متن نمونه انجام نشد.');}
};
function modal(id,title) {
  for(const key of ['tips','reading','pronunciation']) $(key).hidden=key!==id;
  $('heading').textContent=title;
  $('modal').showModal();
}
$('close').onclick=()=>$('modal').close();
$('help').onclick=()=>modal('tips','راهنمای استفاده');
$('preview').onclick=()=>{
  try{$('reading').textContent=normalize($('text').value);showError();modal('reading','پیش‌نمایش خوانش');}
  catch(e){showError(e.message);}
};
$('custom').onclick=()=>{
  $('names').value=names;$('pronError').textContent='';modal('pronunciation','تلفظ نام‌ها');
};
$('save').onclick=()=>{
  try{
    const next=$('names').value;
    const count=Object.keys(dictionary(next)).length;
    names=next;
    $('custom').lastChild.textContent=' تلفظ نام‌ها'+(count?' ('+fa(count)+')':'');
    $('modal').close();
  } catch(e){$('pronError').textContent=e.message;}
};
function time(n){return [Math.floor(n/60),Math.floor(n%60)].map(i=>String(i).padStart(2,'0')).join(':');}
const example=$('example'), reference=$('reference'), output=$('output');
example.onloadedmetadata=example.ontimeupdate=()=>{if(isFinite(example.duration))$('clock').textContent=time(example.paused ? example.duration : example.currentTime);};
if(example.readyState)example.onloadedmetadata();
for(const [audio,button] of [[example,$('listen')],[reference,$('checkVoice')]]){
  button.onclick=async()=>{
    try{if(audio.paused) await audio.play(); else audio.pause();}
    catch{showError('پخش صدا امکان‌پذیر نیست. دوباره تلاش کنید.');}
  };
  audio.onplay=audio.onpause=()=>{
    icon(button.querySelector('i'),audio.paused?'play':'pause');
    if(audio===example){
      example.ontimeupdate();
      button.querySelector('span').textContent=audio.paused?'شنیدن نمونهٔ خروجی':'مکث';
    }
    else button.lastChild.textContent=audio.paused?' پخش نمونه':' مکث';
  };
}
for (const el of [example,reference,output]) el.addEventListener('play',()=>{
  for(const other of [example,reference,output]) if(other!==el)other.pause();
});
function reset(el){
  el.pause();
  if(el.src.startsWith('blob:'))URL.revokeObjectURL(el.src);
  el.removeAttribute('src');el.load();
}
function source(id){
  for(const k of ['empty','recording','ready']) $(k).hidden=k!==id;
  $('demo').disabled=id==='recording';
}
$('remove').onclick=()=>{
  sample=null; reset(reference);source('empty');$('consent').checked=false;showError();
  worker?.terminate(); worker=null;
};
async function load(blob,name) {
  if(busy || loading || recorder) return;
  loading=true;showError();
  try {
    const data=await prepare(blob);
    if(busy)return;
    sample=data;reset(reference);
    reference.src=URL.createObjectURL(wav(sample));
    $('filename').textContent=name+' · '+fa(Math.round(sample.length/rate*10)/10)+' ثانیه';
    $('consent').checked=false;
    source('ready');repaint();
  }catch(e){showError(e.message);if(!sample) source('empty');}
  finally{loading=false;}
}
$('demo').onclick=async()=>{
  try{
    const r=await fetch('./prompt.pcm');
    if(!r.ok) throw Error();
    const pcm=new Int16Array(await r.arrayBuffer());
    await load(wav(Float32Array.from(pcm,n=>n/32768)),'صدای نمونه');
  } catch {showError('دریافت صدای نمونه انجام نشد.');}
};
$('browse').onclick=()=>$('file').click();
$('file').onchange=e=>{const f=e.target.files[0];if(f)load(f,f.name); e.target.value='';};
$('drop').ondragover=e=>{e.preventDefault();if(!busy)$('drop').classList.add('over');};
$('drop').ondragleave=()=>$('drop').classList.remove('over');
$('drop').ondrop=e=>{
  e.preventDefault();$('drop').classList.remove('over');
  const f=e.dataTransfer.files[0];if(f)load(f,f.name);
};
$('record').onclick=async()=>{
  if(loading || busy)return;
  showError();$('record').disabled=true;
  let mic;
  try{
    mic=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:false}});
    if (busy || sample){mic.getTracks().forEach(t=>t.stop());return;}
    const rec=new MediaRecorder(mic), parts=[];
    recorder=rec;rec.ondataavailable=e=>parts.push(e.data);
    rec.onstop=()=>{
      clearInterval(timer);mic.getTracks().forEach(t=>t.stop());recorder=null;
      load(new Blob(parts,{type:rec.mimeType}),'ضبط شما');
    };
    rec.start();source('recording');$('elapsed').textContent='در حال ضبط';
    const start=performance.now();
    timer=setInterval(()=>{
      const sec=(performance.now()-start)/1000;
      $('elapsed').textContent=fa(Math.floor(sec))+' ثانیه از ۵ ثانیه';
      if(sec>=5 && rec.state==='recording')rec.stop();
    },100);
  }catch{
    mic?.getTracks().forEach(t=>t.stop());recorder=null;
    showError('میکروفون در دسترس نیست. دسترسی را بررسی کنید یا فایل انتخاب کنید.');
  }finally{$('record').disabled=false;}
};
$('stop').onclick=()=>{if(recorder?.state==='recording')recorder.stop();};

function running(on){
  busy=on;
  document.querySelectorAll('.panels button, .panels input, #text, #consent').forEach(el=>el.disabled=on);
  $('run').hidden=on;$('cancel').hidden=!on;$('status').hidden=!on;
}
function end(error){
  worker?.terminate();worker=null;running(false);showError(error);
}
$('cancel').onclick=()=>end();
function progress(message,pct){
  $('status').querySelector('p').textContent=message;
  const bar=$('status').querySelector('progress');
  if(pct==null)bar.removeAttribute('value');else bar.value=pct;
}
function receive({data:d}){
  const part=fa(d.at||0)+' از '+fa(d.n||0);
  switch(d.type){
    case 'download':progress('دریافت یا بازیابی مدل از حافظهٔ مرورگر · '+fa(Math.round(d.done/1e6))+' از ۴۹۱ مگابایت',100*d.done/d.total);break;
    case 'prepare':progress('آماده‌سازی مدل…');break;
    case 'voice':progress('تحلیل صدای مرجع…');break;
    case 'phones':progress('آوانویسی فارسی · '+part,100*d.at/d.n);break;
    case 'synthesis':progress('ساخت صدا · بخش '+part,100*(d.at-1)/d.n);break;
    case 'result':
      running(false);reset(output);
      output.src=URL.createObjectURL(wav(d.out));$('download').href=output.src;
      $('result').hidden=false;
      $('review').textContent='صدای مصنوعی · '+fa(Math.round(d.out.length/rate*10)/10)+' ثانیه · '+fa(d.units.length)+' بخش'+
        (d.flags.length?' · لطفاً بخش‌های '+d.flags.map(fa).join('، ')+' را برای تکرار یا حذف واژه بررسی کنید.':' · پیش از استفاده، تلفظ و کامل بودن متن را بررسی کنید.');
      $('result').scrollIntoView({behavior:'smooth',block:'nearest'});break;
    case 'error':end(/[آ-ی]/.test(d.message)?d.message:'اجرای مدل ممکن نشد. مرورگر به‌روز دسکتاپ یا نسخهٔ کولب را امتحان کنید.');break;
  }
}
$('studio').onsubmit=e=>{
  e.preventDefault();if (busy)return;
  try {
    if(!sample) throw Error('ابتدا صدای مرجع را ضبط یا انتخاب کنید.');
    if(!$('consent').checked)throw Error('اجازهٔ استفاده از صدا را تأیید کنید.');
    const text=$('text').value;normalize(text);
    if(!window.isSecureContext || !window.Worker || !window.WebAssembly) throw Error('از نسخهٔ جدید کروم یا اج در یک صفحهٔ امن استفاده کنید.');
    showError();running(true);$('result').hidden=true;
    reference.pause();example.pause();output.pause();
    progress('راه‌اندازی پردازش محلی…');
    if(!worker)worker=new Worker('./worker.js',{type:'module'});
    worker.onerror=()=>end('بارگیری مدل ممکن نشد. صفحه را بازخوانی کنید یا نسخهٔ کولب را امتحان کنید.');
    worker.onmessage=receive;
    worker.postMessage({samples:sample,text,names});
  } catch(e){running(false);showError(e.message);}
};
