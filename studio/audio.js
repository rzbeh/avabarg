// Decode arbitrary browser-supported formats locally. Only signed 16-bit mono
// samples at 24 kHz and a canonical 44-byte header cross the API boundary.
export const rate=24000;
export function wav(samples) {
  const buffer=new ArrayBuffer(44+samples.length*2), view=new DataView(buffer);
  const string=(at,s)=>[...s].forEach((c,i)=>view.setUint8(at+i,c.charCodeAt(0)));
  const short=(at,n)=>view.setUint16(at,n,true), long=(at,n)=>view.setUint32(at,n,true);
  string(0,'RIFF');long(4,buffer.byteLength-8);string(8,'WAVEfmt ');long(16,16);
  short(20,1);short(22,1);long(24,rate);long(28,rate*2);short(32,2);short(34,16);
  string(36,'data');long(40,samples.length*2);
  samples.forEach((v,i)=>view.setInt16(44+2*i, Math.round(32767*Math.max(-1, Math.min(1,v))),true));
  return new Blob([buffer],{type:'audio/wav'});
}

export async function decode(blob,max=75){
  if(!blob.size || blob.size>30*1024*1024) throw Error('یک فایل صوتی تا ۳۰ مگابایت انتخاب کن.');
  const ctx=new OfflineAudioContext(1,1,rate);
  let audio;
  try {audio=await ctx.decodeAudioData(await blob.arrayBuffer());}
  catch{throw Error('این فایل خوانده نشد. یک فایل صوتی با فرمت WAV یا MP3 امتحان کن.');}
  if(max && (audio.duration<2 || audio.duration>max)) throw Error('مدت صدا باید بین ۲ و ۷۵ ثانیه باشد.');
  const mono=new Float32Array(audio.length);
  for(let c=0;c<audio.numberOfChannels;c++){
    const x=audio.getChannelData(c);
    for(let i=0;i<x.length;i++) mono[i]+=x[i]/audio.numberOfChannels;
  }
  if(max && mono.reduce((a,b)=>a+b*b,0)/mono.length<0.000004) throw Error('صدا خیلی ضعیف است. کمی نزدیک‌تر به میکروفون حرف بزن.');
  return mono;
}

export function draw(canvas, samples, fraction=0) {
  if(!samples||!canvas.clientWidth) return;
  const ratio=devicePixelRatio || 1, w=canvas.clientWidth,h=canvas.clientHeight;
  const bins=Math.max(1,Math.floor(w/4));
  if(canvas.width!==Math.round(w*ratio)||canvas.height!==Math.round(h*ratio)){
    canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);
  }
  const ctx=canvas.getContext('2d');
  ctx.setTransform(ratio,0,0,ratio,0,0);
  ctx.clearRect(0,0,w,h);
  const values=[];
  const width=samples.length/bins;
  const stride=Math.max(1,Math.floor(width/120));
  for(let b=0;b<bins;b++){
    let sum=0,n=0;
    for(let i=Math.floor(b*width);i<(b+1)*width && i<samples.length;i+=stride){sum+=samples[i]**2;n++;}
    values.push((sum/Math.max(1,n))**0.32);
  }
  const max=Math.max(0.02,...values);
  values.forEach((v,i)=>{
    const bar=Math.max(2,v*(h-4)/max);
    ctx.fillStyle=i<bins*fraction?'#c53a20':'#544e42';
    ctx.fillRect(i*4,(h-bar)/2,2.25,bar);
  });
}
