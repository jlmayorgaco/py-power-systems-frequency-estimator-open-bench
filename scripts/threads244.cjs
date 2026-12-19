"use strict";
const fs=require("fs"), path=require("path"), http=require("http");
const {chromium}=require("C:/Users/walla/AppData/Local/npm-cache/_npx/31e32ef8478fbf80/node_modules/playwright");
const out=process.argv[2], web=process.argv[3];
const exe="C:/Users/walla/AppData/Local/ms-playwright/chromium_headless_shell-1234/chrome-headless-shell-win64/chrome-headless-shell.exe";
const server=http.createServer((req,res)=>{
  if(req.url==="/unsupported"){res.setHeader("Content-Type","text/html");res.end("<!doctype html><title>Unisolated</title>");return;}
  res.setHeader("Cross-Origin-Opener-Policy","same-origin");
  res.setHeader("Cross-Origin-Embedder-Policy","require-corp");
  res.setHeader("Cross-Origin-Resource-Policy","same-origin");
  const url=new URL(req.url,"http://127.0.0.1");
  if(url.pathname==="/"){res.setHeader("Content-Type","text/html");res.end("<!doctype html><title>Thread benchmark</title>");return;}
  const match=/^\/(out|web)\/([a-zA-Z0-9_.-]+)$/.exec(url.pathname);
  if(!match){res.writeHead(404).end();return;}
  const file=path.join(match[1]==="out"?out:web,match[2]);
  if(!fs.existsSync(file)){res.writeHead(404).end();return;}
  res.setHeader("Content-Type",file.endsWith(".wasm")?"application/wasm":file.endsWith(".js")?"text/javascript":"application/octet-stream");
  fs.createReadStream(file).pipe(res);
});
(async()=>{
 await new Promise(r=>server.listen(0,"127.0.0.1",r));
 let browser;
 try{
  browser=await chromium.launch({executablePath:exe,headless:true,args:["--no-sandbox"]});
  const page=await browser.newPage();
  page.setDefaultTimeout(120000);
  await page.goto("http://127.0.0.1:"+server.address().port);
  const result=await page.evaluate(async()=>{
   if(!crossOriginIsolated||typeof SharedArrayBuffer==="undefined") throw Error("Shared memory unavailable");
   const now=()=>performance.now(), manifest=await (await fetch("/web/manifest.json")).json();
   const cold={}, modules={};
   for(const kind of ["portable","simd"]){
    const begin=now(), bytes=await (await fetch("/web/"+manifest.modules[kind].file)).arrayBuffer();
    const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),v=>v.toString(16).padStart(2,"0")).join("");
    if(hash!==manifest.modules[kind].sha256) throw Error("Wasm digest mismatch");
    const {instance}=await WebAssembly.instantiate(bytes);
    instance.exports._initialize();
    modules[kind]=instance.exports;
    cold[kind]=now()-begin;
   }
   const begin=now();
   await new Promise((resolve,reject)=>{let s=document.createElement("script");s.src="/out/thread.js";s.onload=resolve;s.onerror=reject;document.head.appendChild(s);});
   const thread=await createThreads244({locateFile:f=>"/out/"+f});
   cold.threaded=now()-begin;
   const rows=[], parity=[];
   for(const count of [1,8,32,128]){
    const n=8001, size=count*n, raw=await (await fetch("/out/data-"+count+".bin")).arrayBuffer();
    const y=new Float64Array(raw,0,size), truth=new Float64Array(raw,size*8,size);
    const valid=new Uint8Array(raw,size*16,size), age=new Uint8Array(raw,size*17,size);
    const py=thread._malloc(size*8), pt=thread._malloc(size*8), po=thread._malloc(size*8);
    if(!py||!pt||!po) throw Error("Allocation failed");
    function reduce(out,offset){
      const results=[];
      for(let s=0;s<count;s++){
       let total=0,num=0,maxAge=0;
       for(let i=0;i<n;i++){let k=s*n+i, v=out[offset+k]; if(valid[k]&&Number.isFinite(v)){total+=v;num++;maxAge=Math.max(maxAge,age[k]);}}
       if(!num) throw Error("No valid samples");
       results.push([Math.sqrt(total/num),num,maxAge]);
      }
      return results;
    }
    const scratch=new Float64Array(size);
    function checkTerms(out, offset, start, stop){
      let max=0, missing=0;
      for(let k=start;k<stop;k++){
       const d=y[k]-truth[k], expected=d*d, actual=out[offset+k-start];
       if(Number.isFinite(actual)!==Number.isFinite(expected)) throw Error("Missing mask mismatch");
       if(Number.isFinite(expected)){max=Math.max(max,Math.abs(actual-expected));}
       else missing++;
      }
      if(max!==0) throw Error("Term mismatch "+max);
      return {max,missing};
    }
    function run(kind,w,verify=false){
      if(kind==="threaded"){
       thread.HEAPF64.set(y,py/8);thread.HEAPF64.set(truth,pt/8);
       if(thread._terms_batch(py,pt,po,count,n,w)) throw Error("Thread failure");
       if(verify) checkTerms(thread.HEAPF64,po/8,0,size);
       scratch.set(thread.HEAPF64.subarray(po/8,po/8+size));
       return reduce(scratch,0);
      }
      const mod=modules[kind], base=mod.ofb_wire()+256, a=base/8, b=a+n, o=b+n;
      const heap=new Float64Array(mod.memory.buffer);
      for(let s=0;s<count;s++){
       heap.set(y.subarray(s*n,(s+1)*n),a);heap.set(truth.subarray(s*n,(s+1)*n),b);
       if(mod.ofb_terms(base,base+8*n,base+16*n,n)) throw Error("Wasm terms failure");
       if(verify) checkTerms(heap,o,s*n,(s+1)*n);
       scratch.set(heap.subarray(o,o+n),s*n);
      }
      return reduce(scratch,0);
    }
    const configs=[["portable",1],["simd",1],["threaded",1],["threaded",2],["threaded",4]];
    const reference=run("portable",1);
    for(const [kind,w] of configs){
      const got=run(kind,w,true);
      let max=0;
      for(let s=0;s<count;s++)for(let j=0;j<3;j++)max=Math.max(max,Math.abs(got[s][j]-reference[s][j]));
      if(max!==0) throw Error("Parity failure "+kind+" "+max);
      parity.push({count,kind,workers:w,max_difference:max});
    }
    for(let rep=0;rep<5;rep++)for(let j=0;j<configs.length;j++){
     const [kind,w]=configs[(j+rep)%configs.length], start=now();
     run(kind,w);
     rows.push({count,kind,workers:w,rep,ms:now()-start});
    }
    thread._free(py);thread._free(pt);thread._free(po);
   }
   return {cold,parity,rows,isolated:crossOriginIsolated,logicalCpus:navigator.hardwareConcurrency,userAgent:navigator.userAgent};
  });
  const unsupported=await browser.newPage();
 await unsupported.goto("http://127.0.0.1:"+server.address().port+"/unsupported");
 result.unsupportedRejected=await unsupported.evaluate(()=>{
   try {if(!crossOriginIsolated||typeof SharedArrayBuffer==="undefined") throw Error("Shared memory unavailable"); return false;}
   catch(e){return String(e).includes("Shared memory unavailable");}
 });
 await unsupported.close();
 if(!result.unsupportedRejected) throw Error("Unexpected unisolated support");
 fs.writeFileSync(path.join(out,"browser.json"),JSON.stringify(result,null,2));
  console.log(JSON.stringify(result.cold));
 }finally{if(browser)await browser.close();server.close();}
})().catch(e=>{console.error(e);process.exitCode=1;server.close();});
