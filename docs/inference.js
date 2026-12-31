import * as ort from './vendor/ort.wasm.min.mjs';
import {arrays, vocabulary, download} from './weights.js';
import {replayScore} from './sound.js';
import {normalize, dictionary, convert, restore, phrases, plan} from './reading.js';

ort.env.wasm.numThreads=1;
ort.env.wasm.wasmPaths=new URL('./vendor/', import.meta.url).href;
ort.env.logLevel='error';
const f32 = (data, ...shape)=>new ort.Tensor('float32',data,shape);
const ids = tokens=>new ort.Tensor('int64',BigInt64Array.from(tokens,BigInt),[1,tokens.length]);
const rate = 24000;

export async function init(progress) {
  const file=await download(progress);
  const tokenize=vocabulary(await file('tokenizer_ph.model'));
  const weights=arrays(await file('weights.npz'));
  const decoderState=Object.entries(arrays(await file('decode_state_init.npz')));
  async function graph(name, separate=true) {
    const bytes=await file(name+'.onnx');
    const path=name+'.onnx.data';
    const externalData=separate ? [{path,data:await file(path)}] : [];
    progress({type:'prepare',name});
    return ort.InferenceSession.create(bytes,{executionProviders:['wasm'],externalData});
  }
  const encoder=await graph('g2p_encoder',false);
  const decoder=await graph('g2p_decoder');
  const mimi=await graph('mimi_encoder');
  const audio=await graph('mimi_decoder_step_kv');
  const lm=await graph('flow_lm_step');
  return {encoder,decoder,mimi,audio,lm,tokenize,weights,decoderState};
}

async function phonemize(net, words, lexicon) {
  if (words.length===1 && lexicon[words[0]]) return [lexicon[words[0]]];
  const bytes=new TextEncoder().encode(words.join(' '));
  const {hidden}=await net.encoder.run({input_ids:ids(Array.from(bytes,b=>b+3))});
  const tokens=[0];
  for (let step=0;step<Math.min(210,bytes.length*2+16);step++) {
    const {logits}=await net.decoder.run({decoder_input_ids:ids(tokens),encoder_hidden:hidden});
    const row=logits.data.subarray(-384);
    let next=0;
    for (let i=1;i<384;i++) if(row[i]>row[next]) next=i;
    if (next===1) break;
    tokens.push(next);
  }
  const raw=new TextDecoder().decode(Uint8Array.from(tokens.slice(1).filter(v=>v>=3 && v<259),v=>v-3));
  const phones=convert(raw);
  if (phones.length===words.length && phones.every(Boolean) && !raw.includes('�')) return restore(words,phones,lexicon);
  if (words.some(w=>w.includes('\u200c'))) {
    const joined=words.map(w=>w.replace(/\u200c/g,''));
    const retry=await phonemize(net,joined,lexicon);
    return restore(words,retry,lexicon);
  }
  if (words.length===1) throw Error('لطفاً تلفظ این واژه را وارد کنید «'+words[0]+'»');
  const mid=Math.floor(words.length/2);
  const left=await phonemize(net,words.slice(0,mid),lexicon);
  return left.concat(await phonemize(net,words.slice(mid),lexicon));
}

function noise() {
  const z=new Float32Array(32);
  for (let i=0;i<32;i+=2) {
    const r=Math.sqrt(-0.6*Math.log(1-Math.random())), theta=2*Math.PI*Math.random();
    z[i]=r*Math.cos(theta);
    z[i+1]=r*Math.sin(theta);
  }
  return z;
}

// Update only the slices produced by this step. ONNX returns the new KV rows,
// not the full attention history. There are six layers with a key and value each.
async function advance(net, state, sequence, text) {
  const length=sequence.length/32+text.length/1024;
  if (state.pos+length>384) throw Error('ظرفیت مدل پر شد. جمله را کوتاه‌تر کنید.');
  const {latent,eos,new_kv}=await net.lm.run({
    sequence:f32(sequence,1,sequence.length/32,32),
    text_emb:f32(text,1,text.length/1024,1024),
    cache:f32(state.cache,6,2,384,16,64),
    noise:f32(noise(),1,32),
    offset:new ort.Tensor('int64',BigInt64Array.of(BigInt(state.pos)),[])
  });
  const stride=1024*length;
  for(let i=0;i<12;i++) state.cache.set(new_kv.data.subarray(i*stride,(i+1)*stride),(i*384+state.pos)*1024);
  state.pos+=length;
  return {frame:latent.data,stop:!!eos.data[0]};
}

async function condition(net, samples) {
  const {latent}=await net.mimi.run({audio:f32(samples,1,1,samples.length)});
  const features=latent.data, proj=net.weights.speaker_proj.data;
  const speaker=new Float32Array((features.length/32+1)*1024);
  speaker.set(net.weights.bos_before_voice.data);
  for(let row=0;row<features.length/32;row++) {
    for (let k=0;k<1024;k++) {
      let sum=0;
      for (let j=0;j<32;j++) sum+=features[row*32+j]*proj[k*32+j];
      speaker[(row+1)*1024+k]=sum;
    }
  }
  const state={pos:0,cache:new Float32Array(12*384*1024),samples};
  await advance(net,state,new Float32Array(),speaker);
  return state;
}

async function decode(net,frames) {
  const state={}, keys=[];
  net.decoderState.forEach(([key,arr],i)=>{
    if(key.endsWith('.cache')) keys.push('s'+i);
    state['s'+i]=new ort.Tensor(arr.kind,arr.data.slice(),arr.dims);
  });
  const {emb_std,emb_mean}=net.weights;
  const pcm=new Float32Array(1920*frames.length);
  for(let i=0;i<frames.length;i++) {
    const x=frames[i].map((v,k)=>v*emb_std.data[k]+emb_mean.data[k]);
    const out=await net.audio.run({latent:f32(x,1,1,32),...state});
    pcm.set(out.audio.data,1920*i);
    let small=0;
    for (const key of Object.keys(state)) {
      const slot=keys.indexOf(key);
      if (slot<0) state[key]=out['s'+(small++)+'o'];
      else {
        const kv=out['kv'+slot].data;
        for (let j=0;j<2;j++) state[key].data.set(kv.subarray(j*8192,(j+1)*8192),(j*2048+i*16)*512);
      }
    }
  }
  return pcm;
}

function trim(pcm) {
  let peak=0;
  for (const v of pcm) peak=Math.max(peak,Math.abs(v));
  if (!(peak>0.001) || !isFinite(peak)) return new Float32Array();
  let start=0, end=pcm.length;
  while (Math.abs(pcm[start])<0.015*peak) start++;
  while (Math.abs(pcm[end-1])<0.015*peak) end--;
  const y=pcm.slice(Math.max(0,start-960),end+1920);
  for(let i=0;i<Math.min(192,y.length/2);i++){
    y[i]*=i/192;
    y[y.length-1-i]*=i/192;
  }
  return y;
}

async function segment(net, voice, text) {
  const tokens=text.split(' ').flatMap(net.tokenize);
  const vectors=new Float32Array(tokens.length*1024), table=net.weights.lut_weight.data;
  tokens.forEach((id,i)=>vectors.set(table.subarray(id*1024,(id+1)*1024),i*1024));
  const limit=Math.min(125,Math.ceil((tokens.length/3+2)*12.5));
  let best=new Float32Array();
  for (let trial=0;trial<3;trial++) {
    const state={pos:voice.pos,cache:voice.cache.slice()};
    const frames=[];
    let after=-1, seq=new Float32Array(32).fill(NaN);
    for(let step=0;step<limit;step++){
      const {frame,stop}=await advance(net,state,seq,step ? new Float32Array() : vectors);
      frames.push(frame);
      seq=frame;
      if(after>=0 && --after===0) break;
      if(stop && after<0) after=4;
    }
    if (after<0 && trial<2) continue;
    const y=trim(await decode(net,frames));
    if (replayScore(voice.samples,y)>0.48) continue;
    if (after>=0 && y.length>rate*Math.max(0.2,0.08*text.split(' ').length)) return {y,review:false};
    if (y.length>best.length) best=y;
  }
  if (best.length<rate*0.16) throw Error('خروجی کوتاه بود یا بخشی از صدای مرجع تکرار شد. نمونه‌صدای دیگری امتحان کنید.');
  return {y:best,review:true};
}

export async function render(net, {samples,text,names}, progress) {
  const lexicon=dictionary(names), groups=phrases(normalize(text)), units=[];
  progress({type:'voice'});
  const voice=await condition(net,samples);
  for (const [i,group] of groups.entries()) {
    progress({type:'phones',at:i+1,n:groups.length});
    const ph=await phonemize(net,group.words,lexicon);
    units.push(...plan(ph,ph.map(w=>net.tokenize(w).length),group.gap));
  }
  const wav=[], flags=[];
  let total=0, peak=0;
  for (const [i,unit] of units.entries()) {
    progress({type:'synthesis',at:i+1,n:units.length});
    const {y,review}=await segment(net,voice,unit.text);
    for(const v of y) peak=Math.max(peak,Math.abs(v));
    if(review) flags.push(i+1);
    wav.push({offset:total,y});
    total+=y.length+(i===units.length-1 ? 0 : Math.round(rate*unit.gap));
  }
  const out=new Float32Array(total);
  for(const {offset,y} of wav) out.set(y,offset);
  for(let i=0;i<out.length;i++) out[i]*=0.94/peak;
  return {out,flags,units};
}
