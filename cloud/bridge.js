// Only the parent Streamlit page can deliver replies. Originals stay in this
// frame until the visitor explicitly starts synthesis.
const pending=new Map();
const send=(type,props={})=>window.parent.postMessage({isStreamlitMessage:true,type:"streamlit:"+type,...props},location.origin);
window.addEventListener("message",event=>{
  if(event.source!==window.parent || event.origin!==location.origin || event.data?.type!=="streamlit:render")return;
  const reply=event.data.args?.reply;
  if(reply)pending.get(reply.seq)?.(reply);
});
send("componentReady",{apiVersion:1});
const resize=()=>send("setFrameHeight",{height:Math.ceil(document.body.getBoundingClientRect().height)+6});
new ResizeObserver(resize).observe(document.body);
resize();

function encode(buf){
  const data=new Uint8Array(buf), chunks=[];
  for(let i=0;i<data.length;i+=16384)chunks.push(String.fromCharCode(...data.subarray(i,i+16384)));
  return btoa(chunks.join(""));
}
export async function cloudFetch(path,init={}){
  if(!path.startsWith("/v1/"))return window.fetch(path,init);
  const action=init.method==="POST"?path.split("/").pop():init.method==="DELETE"?"delete":path.endsWith("/audio")?"audio":"status";
  const seq=crypto.randomUUID();
  const value={action,seq,key:init.headers.Authorization.slice(7)};
  if(init.body){
    value.consent=init.headers["X-Voice-Consent"]==="granted";
    value.audio=encode(await init.body.arrayBuffer());
  }
  if(init.signal?.aborted)throw new DOMException("Cancelled","AbortError");
  const response=await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>{pending.delete(seq);reject(new TypeError("Session timeout"));},45000);
    pending.set(seq,reply=>{clearTimeout(timer);pending.delete(seq);resolve(reply)});
    send("setComponentValue",{value,dataType:"json"});
  });
  let result=response.status===204?null:JSON.stringify(response.body);
  if(response.status===200&&action==="audio")result=Uint8Array.from(atob(response.body),c=>c.charCodeAt(0));
  return new Response(result,{status:response.status});
}
