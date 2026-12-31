import {init, render} from './inference.js';
let net;
let last=0;
function progress(event) {
  if(event.type==='download' && performance.now()-last<130) return;
  last=performance.now();
  self.postMessage(event);
}
self.onmessage=async ({data})=>{
  try {
    net ??= await init(progress);
    const result=await render(net,data,progress);
    self.postMessage({type:'result',...result},[result.out.buffer]);
  } catch(e) {
    console.error(e);
    self.postMessage({type:'error',message:e.message || String(e)});
  }
};
