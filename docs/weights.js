// Readers for this pinned export's stored NPZ/NPY files and SentencePiece BPE.
const utf8 = new TextDecoder();
const base = 'https://huggingface.co/Nimaone/pocket-tts-farsi-v2-onnx/resolve/c9ab49b418c551b003b8711fad9545f9518b9607/';
const block = 8 * 1024 * 1024;

export async function download(progress) {
  const index = await (await fetch('./models.json')).json();
  const total = Object.values(index).reduce((sum,[n]) => sum+n, 0);
  let count = 0;
  let cache;
  try { cache=await caches.open('avabarg-onnx-v1'); } catch { /* Private browsing can disable storage. */ }
  return async function file(name) {
    const [size, sha] = index[name], bytes = new Uint8Array(size);
    const id = off => new URL('./weights/'+sha+'/'+off, location.href).href;
    let off = 0;
    const report = () => progress({type:'download', done: count + off, total});
    while (cache && off < size) {
      const part = await cache.match(id(off)).catch(()=>null);
      if (!part) break;
      const data = new Uint8Array(await part.arrayBuffer());
      if (data.length !== Math.min(block,size-off)) break;
      bytes.set(data, off);
      off += data.length;
      report();
    }
    let saved = off;
    for (let tries = 0; off < size; tries++) {
      try {
        const response = await fetch(base+name, {headers:off ? {Range:'bytes='+off+'-'} : {}});
        if (!response.ok) throw Error('HTTP ' + response.status);
        if (response.status === 200) off = 0;
        const reader = response.body.getReader();
        while (true) {
          const {done, value} = await reader.read();
          if (done) break;
          bytes.set(value,off);
          off += value.length;
          report();
          while (cache && (off-saved>=block || (off===size && saved<off))) {
            const end = Math.min(size, saved+block);
            await cache.put(id(saved),new Response(bytes.slice(saved,end))).catch(()=>{});
            saved=end;
          }
        }
        if (off!==size) throw Error('Incomplete file');
      } catch (e) {
        if (tries>=3) throw Error('دریافت مدل از هاگینگ‌فیس کامل نشد. اتصال را بررسی و دوباره تلاش کنید. '+name);
        await new Promise(resolve=>setTimeout(resolve,1000*(tries+1)));
      }
    }
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-256',bytes));
    if (Array.from(digest,b=>b.toString(16).padStart(2,'0')).join('') !== sha) {
      if (cache) for (let i=0;i<size;i+=block) await cache.delete(id(i));
      throw Error('دریافت فایل مدل ناقص بود. دوباره تلاش کنید.');
    }
    count+=size;
    return bytes;
  };
}

export function arrays(bytes) {
  const dv = new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
  const u16 = n=>dv.getUint16(n,true), u32=n=>dv.getUint32(n,true);
  const str = (a,b) => utf8.decode(bytes.subarray(a,b));
  const out={};
  // Read the central directory for true sizes (local headers use ZIP64).
  let pos = u32(bytes.length-6);
  while (u32(pos)===0x02014b50) {
    const local = u32(pos+42), nameLen=u16(pos+28);
    const key=str(pos+46,pos+46+nameLen).replace(/\.npy$/,'');
    const at=local+30+u16(local+26)+u16(local+28);
    if (u16(pos+10)!==0 || str(at+1,at+6)!=='NUMPY') throw Error('Unexpected NPZ');
    const start=at+10+u16(at+8), header=str(at+10,start);
    const dtype=header.match(/'descr': '(.+?)'/)[1];
    const dims=header.match(/'shape': \((.*?)\)/)[1].split(',').filter(v=>v.trim()).map(Number);
    const [kind, ctor]={'<f4':['float32',Float32Array],'<i8':['int64',BigInt64Array],'|b1':['bool',Uint8Array]}[dtype];
    const data=new ctor(bytes.slice(start,at+u32(pos+24)).buffer);
    out[key]={kind,dims,data};
    pos+=46+nameLen+u16(pos+30)+u16(pos+32);
  }
  return out;
}

// SentencePiece's pinned BPE ranks descend in model order. Merge the
// highest-ranked adjacent pair first, resolving ties from left to right.
export function vocabulary(bytes) {
  const rank=new Map();
  let i=0;
  function read() {
    let n=0, shift=0;
    do {
      const byte=bytes[i++];
      n|=(byte&127)<<shift;
      if (byte<128) return n;
      shift+=7;
    } while(shift<32);
    throw Error('Invalid tokenizer');
  }
  while (read()===10) {
    const len=read(), end=i+len;
    if (read()!==10) throw Error('Invalid vocabulary');
    const n=read();
    rank.set(utf8.decode(bytes.subarray(i,i+n)),rank.size);
    i=end;
  }
  if (rank.size!==4000) throw Error('Unexpected tokenizer size');
  return word => {
    const pieces=[...'▁'+word.replace(/1/g,'')];
    for (;;) {
      let pick=-1, lowest=Infinity;
      for (let j=0;j+1<pieces.length;j++) {
        const id=rank.get(pieces[j]+pieces[j+1]);
        if (id<lowest) { pick=j; lowest=id; }
      }
      if (pick===-1) break;
      pieces.splice(pick,2,pieces[pick]+pieces[pick+1]);
    }
    return pieces.map(piece=>{
      if (!rank.has(piece)) throw Error('آوانویسی ناشناخته است. تلفظ را بررسی کنید. '+piece);
      return rank.get(piece);
    });
  };
}
