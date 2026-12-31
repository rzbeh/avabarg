export const rate=24000;
export function wav(samples) {
  const buffer=new ArrayBuffer(44+samples.length*2), v=new DataView(buffer);
  const str=(at,s)=>[...s].forEach((c,i)=>v.setUint8(at+i,c.charCodeAt(0)));
  const short=(at,n)=>v.setUint16(at,n,true), long=(at,n)=>v.setUint32(at,n,true);
  str(0,'RIFF'); long(4,buffer.byteLength-8); str(8,'WAVEfmt '); long(16,16);
  short(20,1); short(22,1); long(24,rate); long(28,rate*2); short(32,2); short(34,16);
  str(36,'data'); long(40,samples.length*2);
  samples.forEach((s,i)=>v.setInt16(44+2*i,Math.round(32767*Math.max(-1,Math.min(1,s))),true));
  return new Blob([buffer],{type:'audio/wav'});
}
export async function prepare(blob) {
  if (!blob?.size || blob.size>20*1024*1024) throw Error('یک فایل صوتی تا ۲۰ مگابایت انتخاب کنید.');
  const ctx=new OfflineAudioContext(1,1,rate);
  let audio;
  try {audio=await ctx.decodeAudioData(await blob.arrayBuffer());}
  catch {throw Error('فایل صوتی خوانده نشد. فایل WAV یا MP3 را امتحان کنید.');}
  if(audio.duration<2) throw Error('حداقل دو ثانیه صدای واضح لازم است.');
  const mono=new Float32Array(Math.min(audio.length,rate*30));
  for(let c=0;c<audio.numberOfChannels;c++){
    const x=audio.getChannelData(c);
    for (let i=0;i<mono.length;i++) mono[i]+=x[i]/audio.numberOfChannels;
  }
  const dc=mono.reduce((a,b)=>a+b,0)/mono.length;
  let peak=0;
  for(let i=0;i<mono.length;i++){mono[i]-=dc; peak=Math.max(peak,Math.abs(mono[i]));}
  const limit=Math.max(.002,.04*peak);
  let first=-1,last=0,active=0;
  for(let i=0;i<mono.length;i++) if(Math.abs(mono[i])>limit){
    if (first===-1) first=i;
    last=i;active++;
  }
  if(active<rate*.1 || last-first<rate*1.5) throw Error('گفتار کافی نیست. سه تا پنج ثانیه در محیطی آرام ضبط کنید.');
  const start=Math.max(0,first-2400);
  const samples=mono.slice(start,Math.min(last+2400,start+rate*5));
  const gain=Math.min(8,0.82/peak);
  return samples.map(v=>v*gain);
}
export function draw(canvas, samples) {
  const ratio=window.devicePixelRatio || 1, w=canvas.clientWidth,h=canvas.clientHeight;
  canvas.width=w*ratio;canvas.height=h*ratio;
  const ctx=canvas.getContext('2d');
  ctx.scale(ratio,ratio);
  if(samples){
    ctx.fillStyle='#007563';
    const bins=Math.floor(w/4),n=Math.floor(samples.length/bins);
    for(let i=0;i<bins;i++){
      let max=0;
      for(let j=i*n;j<(i+1)*n;j++) max=Math.max(max,Math.abs(samples[j]));
      ctx.fillRect(i*4,h*.5*(1-max),2,Math.max(2,max*h));
    }
    return;
  }
  const gradient=ctx.createLinearGradient(0,0,w,0);
  for(const [p,color] of [[0,'#00756311'],[.12,'#21877999'],[.32,'#00755fe0'],[.52,'#0088759a'],[.74,'#188572cc'],[.9,'#94ad4daa'],[1,'#adbe560d']])gradient.addColorStop(p,color);
  ctx.strokeStyle=gradient;ctx.lineWidth=0.85;
  for(let i=0;i<39;i++){
    ctx.beginPath();
    const k=i/38;
    for(let x=0;x<=w;x+=0.85){
      const t=x/w;
      const envelope=Math.sin(Math.PI*t)**1.3;
      const y=envelope*(Math.sin(t*16+2.5*k-1)*0.46+Math.cos(t*23-5*k+2)*.21+Math.sin(t*10+4*k-2)*.33+(k-.5)*.65);
      ctx.lineTo(x,h*(.5+.41*y));
    }
    ctx.stroke();
  }
}
