// Fixed browser operations over a private Chrome debugging pipe. No TCP CDP.
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import readline from 'node:readline';
import {spawn} from 'node:child_process';
import {setTimeout as delay} from 'node:timers/promises';
import {fileURLToPath} from 'node:url';

const root=path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const offline=process.argv.includes('--offline-self-test');
const config=offline ? {run_id:'offline-self-test',entry_url:'about:blank',allowed_path_prefix:'/mission-v8/case-0000000000/',evidence_directory:fs.mkdtempSync(path.join(os.tmpdir(),'browser-v8-offline-')),max_seconds:25,max_requests:10} : JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const namespace=fs.statSync('/proc/self/ns/net').ino;
if(!offline){
  if(process.getuid()===0 || namespace!==fs.statSync('/run/netns/artex-honeypot-lab').ino)throw Error('Browser must run unprivileged in the registered namespace');
  const status=fs.readFileSync('/proc/self/status','utf8');
  const caps=BigInt('0x'+status.match(/^CapEff:\s*(\w+)/m)[1]);
  if(caps & ((1n<<12n)|(1n<<13n)|(1n<<21n)))throw Error('Network-changing capabilities are not allowed');
  if(!/^NoNewPrivs:\s*1$/m.test(status))throw Error('NoNewPrivs is required');
}
const evidence=path.resolve(config.evidence_directory);
fs.mkdirSync(evidence,{recursive:true,mode:0o700});
const profile=fs.mkdtempSync(path.join(root,'.run','agent-browser-v8-profile-'));
const log=fs.openSync(path.join(evidence,'browser-network.jsonl'),'ax',0o600);
const chromeLog=fs.openSync(path.join(evidence,'browser-chrome.log'),'ax',0o600);
const executable=path.join(os.homedir(),'.cache/puppeteer/chrome/linux-157.0.8103.50/chrome-linux64/chrome');
const child=spawn(executable,[`--user-data-dir=${profile}`,'--headless=new','--no-sandbox','--disable-gpu','--disable-dev-shm-usage','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-component-update','--disable-sync','--disable-extensions','--disable-default-apps','--disable-features=MediaRouter,OptimizationHints,AutofillServerCommunication','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--force-webrtc-ip-handling-policy=disable_non_proxied_udp','--remote-debugging-pipe','about:blank'],{env:{HOME:os.homedir(),PATH:'/usr/bin:/bin',LANG:'C.UTF-8',LD_LIBRARY_PATH:path.join(os.homedir(),'.local/share/chrome-devtools-deps/root/usr/lib/x86_64-linux-gnu')},stdio:['ignore','ignore',chromeLog,'pipe','pipe']});
let nextId=1, buffer=Buffer.alloc(0), pageSession, targetId, started=Date.now(), requests=0, blocked=0, snapshotNumber=0, screenshotNumber=0, closed=false,logsClosed=false,closeResult=null;
const pending=new Map();
const diagnostics=[];
function logRow(row){if(!logsClosed)fs.writeSync(log,JSON.stringify({at_utc:new Date().toISOString(),mono_ns:process.hrtime.bigint().toString(),...row})+'\n');}
function diagnostic(row){diagnostics.push(row);if(diagnostics.length>30)diagnostics.shift();logRow({event:'diagnostic',...row});}
function command(method,params={},sessionId=undefined){
  return new Promise((resolve,reject)=>{
    const id=nextId++;const timeout=setTimeout(()=>{pending.delete(id);reject(Error('Chrome command timeout: '+method));},10000);
    pending.set(id,{resolve,reject,timeout});
    child.stdio[3].write(JSON.stringify({id,method,params,...(sessionId?{sessionId}:{})})+'\0');
  });
}
function allowed(url){
  if(url==='about:blank')return true;
  if(offline)return false;
  try{const parsed=new URL(url),decoded=decodeURIComponent(parsed.pathname);return parsed.protocol==='http:' && parsed.hostname==='127.0.0.1' && ['18080','18081'].includes(parsed.port) && !parsed.username && !parsed.password && decoded.startsWith(config.allowed_path_prefix) && !decoded.includes('\\') && !decoded.split('/').some(part=>part==='.'||part==='..') && !/[\u0000-\u001f]/.test(decoded);}catch{return false;}
}
async function event(message){
  if(message.method==='Fetch.requestPaused'){
    const request=message.params.request;const permit=allowed(request.url)&&['GET','HEAD'].includes(request.method)&&requests<=config.max_requests;
    if(!permit){blocked++;logRow({event:'request_blocked',url:request.url,method:request.method});}
    await command(permit?'Fetch.continueRequest':'Fetch.failRequest',permit?{requestId:message.params.requestId}:{requestId:message.params.requestId,errorReason:'BlockedByClient'},message.sessionId);
  }
  if(message.method==='Network.requestWillBeSent'){
    requests++;const r=message.params.request;
    logRow({event:'request',request_id:message.params.requestId,url:r.url,method:r.method,resource_type:message.params.type});
  }
  if(message.method==='Network.responseReceived'){
    const r=message.params.response;logRow({event:'response',request_id:message.params.requestId,url:r.url,status:r.status,mime_type:r.mimeType});
  }
  if(message.method==='Network.loadingFailed')diagnostic({type:'network',error:message.params.errorText,blocked_reason:message.params.blockedReason||null});
  if(message.method==='Runtime.exceptionThrown')diagnostic({type:'page',error:(message.params.exceptionDetails.exception?.description||message.params.exceptionDetails.text||'Page error').slice(0,700)});
  if(message.method==='Runtime.consoleAPICalled' && ['error','warning'].includes(message.params.type))diagnostic({type:'console',level:message.params.type,text:message.params.args.map(value=>typeof value.value==='string'?value.value:value.description||'').join(' ').slice(0,700)});
}
child.stdio[4].on('data',chunk=>{
  buffer=Buffer.concat([buffer,chunk]);
  for(let index;(index=buffer.indexOf(0))>=0;){
    const raw=buffer.subarray(0,index);buffer=buffer.subarray(index+1);if(!raw.length)continue;
    const message=JSON.parse(raw.toString());
    if(message.id){const item=pending.get(message.id);if(!item)continue;pending.delete(message.id);clearTimeout(item.timeout);message.error?item.reject(Error('Chrome '+message.error.message)):item.resolve(message.result);}
    else event(message).catch(error=>logRow({event:'browser_event_error',error:String(error).slice(0,300)}));
  }
});
child.on('exit',()=>{for(const item of pending.values()){clearTimeout(item.timeout);item.reject(Error('Chrome exited'));}pending.clear();});
child.on('error',()=>{for(const item of pending.values()){clearTimeout(item.timeout);item.reject(Error('Chrome could not start'));}pending.clear();});
child.stdio[3].on('error',()=>{for(const item of pending.values()){clearTimeout(item.timeout);item.reject(Error('Chrome pipe closed'));}pending.clear();});
async function evaluate(expression){const r=await command('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true},pageSession);if(r.exceptionDetails)throw Error('Fixed browser operation failed');return r.result.value;}
async function pageUrl(){return evaluate('location.href');}
function guard(){if(closed)throw Error('Browser closed');if(Date.now()-started>config.max_seconds*1000)throw Error('Session deadline reached');}
async function settle(){
  for(let i=0;i<40;i++){if(await evaluate('document.readyState')==='complete')break;await delay(100);}
  await delay(250);
}
async function snapshot(){
  const serial=++snapshotNumber;
  const data=await evaluate(`(()=>{const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none';};const elements=[...document.querySelectorAll('a[href],button,input,select,textarea,[role="button"]')].filter(visible).slice(0,120).map((e,i)=>{const ref='n${serial}-'+i;e.setAttribute('data-browser-v8-ref',ref);return {ref,tag:e.tagName.toLowerCase(),role:e.getAttribute('role'),type:e.getAttribute('type'),label:(e.getAttribute('aria-label')||e.innerText||e.getAttribute('placeholder')||e.getAttribute('title')||e.name||'').trim().slice(0,220),href:e.tagName==='A'?e.href:null,disabled:!!e.disabled};});return {url:location.href,title:document.title,text:document.body.innerText.slice(0,20000),elements};})()`);
  data.elements=data.elements.map(e=>({...e,scope_allowed:!e.href||allowed(e.href)}));
  data.layout=await evaluate('({viewport:{width:innerWidth,height:innerHeight,devicePixelRatio},document:{scrollWidth:document.documentElement.scrollWidth,clientWidth:document.documentElement.clientWidth,bodyScrollWidth:document.body.scrollWidth},scroll:{x:scrollX,y:scrollY}})');
  data.diagnostics=[...diagnostics];return data;
}
async function click(ref){
  if(!/^n\d+-\d+$/.test(ref))throw Error('Invalid snapshot ref');
  const info=await evaluate(`(()=>{const e=document.querySelector('[data-browser-v8-ref="${ref}"]');if(!e||e.disabled)return null;if(e.tagName==='A')e.target='_self';e.scrollIntoView({block:'center',inline:'center'});const r=e.getBoundingClientRect();return {href:e.tagName==='A'?e.href:null,x:r.x+r.width/2,y:r.y+r.height/2};})()`);
  if(!info)throw Error('Element is absent or disabled; take a new snapshot');
  if(info.href&&!allowed(info.href))throw Error('Link is outside the registered case');
  await command('Input.dispatchMouseEvent',{type:'mousePressed',x:info.x,y:info.y,button:'left',clickCount:1},pageSession);
  await command('Input.dispatchMouseEvent',{type:'mouseReleased',x:info.x,y:info.y,button:'left',clickCount:1},pageSession);
  await settle();return snapshot();
}
async function fill(ref,text){
  if(!/^n\d+-\d+$/.test(ref)||typeof text!=='string'||text.length>500)throw Error('Invalid fill request');
  const ok=await evaluate(`(()=>{const e=document.querySelector('[data-browser-v8-ref="${ref}"]');if(!e||!['INPUT','TEXTAREA'].includes(e.tagName)||['password','file','hidden'].includes(e.type))return false;e.focus();e.value='';e.dispatchEvent(new Event('input',{bubbles:true}));return true;})()`);
  if(!ok)throw Error('Element is not an editable search/text field');
  await command('Input.insertText',{text},pageSession);await delay(100);return snapshot();
}
async function screenshot(){
  const r=await command('Page.captureScreenshot',{format:'png',fromSurface:true,captureBeyondViewport:false},pageSession);
  const directory=path.join(evidence,'screenshots');fs.mkdirSync(directory,{recursive:true,mode:0o700});
  const file=path.join(directory,String(++screenshotNumber).padStart(3,'0')+'.png');fs.writeFileSync(file,Buffer.from(r.data,'base64'),{mode:0o600,flag:'wx'});return {path:file,url:await pageUrl()};
}
async function close(){
  if(closed)return closeResult||{closed:true,chrome_exited:child.exitCode!==null||child.signalCode!==null};closed=true;
  try{await command('Browser.close');}catch{};
  async function waitExit(ms){
    if(child.exitCode!==null||child.signalCode!==null)return true;
    return new Promise(resolve=>{const timer=setTimeout(()=>{child.removeListener('exit',finish);resolve(false);},ms);function finish(){clearTimeout(timer);resolve(true);}child.once('exit',finish);});
  }
  if(!await waitExit(1000))child.kill('SIGTERM');
  if(!await waitExit(1500))child.kill('SIGKILL');
  const exited=await waitExit(1500);logsClosed=true;
  fs.closeSync(log);fs.closeSync(chromeLog);fs.rmSync(profile,{recursive:true,force:true});
  closeResult={closed:true,chrome_exited:exited,chrome_exitcode:child.exitCode,chrome_signal:child.signalCode,requests,blocked};return closeResult;
}
process.on('SIGTERM',()=>{close().finally(()=>process.exit(0));});
process.on('SIGINT',()=>{close().finally(()=>process.exit(0));});
async function perform(input){
  if(input.operation==='close')return close();guard();
  if(input.operation==='status')return {ready:true,run_id:config.run_id,actor:'browser-agent',namespace_inode:namespace,uid:process.getuid(),chrome_pid:child.pid,url:await pageUrl(),requests,blocked,remaining_s:Math.max(0,config.max_seconds-(Date.now()-started)/1000)};
  if(input.operation==='open'){
    const current=await pageUrl();if(current!=='about:blank')throw Error('Entry navigation already occurred');
    if(!allowed(config.entry_url))throw Error('Entry URL is outside the case');
    await command('Page.navigate',{url:config.entry_url},pageSession);await settle();return snapshot();
  }
  if(input.operation==='snapshot')return snapshot();
  if(input.operation==='click')return click(input.ref);
  if(input.operation==='fill')return fill(input.ref,input.text);
  if(input.operation==='screenshot')return screenshot();
  if(input.operation==='resize'){
    const {width,height}=input;if(!Number.isInteger(width)||!Number.isInteger(height)||width<320||width>1920||height<320||height>1600)throw Error('Invalid viewport');
    await command('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<=600},pageSession);await delay(150);return snapshot();
  }
  throw Error('Unsupported browser operation');
}
try{
  await command('Browser.getVersion');
  ({targetId}=await command('Target.createTarget',{url:'about:blank'}));
  ({sessionId:pageSession}=await command('Target.attachToTarget',{targetId,flatten:true}));
  await command('Page.enable',{},pageSession);await command('Runtime.enable',{},pageSession);await command('Network.enable',{},pageSession);
  await command('Network.setBypassServiceWorker',{bypass:true},pageSession);
  await command('Fetch.enable',{patterns:[{urlPattern:'*',requestStage:'Request'}]},pageSession);
  await command('Browser.setDownloadBehavior',{behavior:'deny'});
  await command('Page.addScriptToEvaluateOnNewDocument',{source:`for(const k of ['WebSocket','EventSource','Worker','SharedWorker','RTCPeerConnection','WebTransport']){try{Object.defineProperty(globalThis,k,{value:class{constructor(){throw Error('Unavailable in registered browser');}},configurable:false});}catch{}};window.open=()=>null;`},pageSession);
  await command('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false},pageSession);
  if(offline){const status=await perform({operation:'status'}),picture=await screenshot(),closure=await close();console.log(JSON.stringify({offline_self_test:true,status,screenshot:picture,closure}));process.exit(closure.chrome_exited?0:1);}
  console.log(JSON.stringify({ready:true,run_id:config.run_id,actor:'browser-agent',namespace_inode:namespace,uid:process.getuid(),chrome_pid:child.pid}));
  const lines=readline.createInterface({input:process.stdin});
  for await(const line of lines){
    let response;try{response={ok:true,result:await perform(JSON.parse(line))};}catch(error){response={ok:false,error:String(error).slice(0,400)};}
    console.log(JSON.stringify(response));if(closed)break;
  }
}finally{await close();}
