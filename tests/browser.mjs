// Run with Node 22.12+ using node --test tests/browser.mjs
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {replayScore, wav} from '../docs/sound.js';
import {normalize, phrases, dictionary, plan} from '../docs/reading.js';

const file = readFileSync(new URL('../docs/prompt.pcm',import.meta.url));
const sample = Float32Array.from(new Int16Array(file.buffer,file.byteOffset,file.length/2), n=>n/32768);

test('a delayed, attenuated copy triggers a retry',()=>{
  const copy=new Float32Array(46000);
  copy.set(sample.slice(19200,42000).map(x=>x*0.25),5800);
  assert.ok(replayScore(sample,copy)>0.98);
  assert.ok(replayScore(sample,sample.slice(63000,110000))<0.48);
  assert.equal(replayScore(sample,new Float32Array(18000)),0);
});

test('WAV uses mono 24 kHz PCM and declares its true size',async()=>{
  const view=new DataView(await wav(sample).arrayBuffer());
  assert.equal(view.getUint32(24,true),24000);
  assert.equal(view.getUint16(22,true),1);
  assert.equal(view.getUint16(34,true),16);
  assert.equal(view.getUint32(40,true),view.byteLength-44);
});

test('normalization, pronunciation and planning preserve the intended words',()=>{
  const text=normalize('در ۱۴۰۵/۲/۱۷، ساعت ۸:۳۰.');
  assert.equal(text,'در هفدهم اردیبهشت سال هزار و چهارصد و پنج، ساعت هشت و سی دقیقه.');
  assert.equal(phrases(text).flatMap(g=>g.words).join(' '),text.replace(/[،.]/g,''));
  assert.equal(dictionary('هوشا=huSA')['هوشا'],'huSA');
  const words=['salAm','hAle1','SomA','Cetor','?ast'];
  assert.equal(plan(words,[1,2,2,2,1],0.34)[0].text,'salAm hAle SomA Cetor ?ast');
});
