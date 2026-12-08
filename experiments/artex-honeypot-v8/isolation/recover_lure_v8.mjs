// Finish an already-started attempt after controller interruption. Never create
// or retry an actor task; the independent root recorder must still be active.
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {createHash} from 'node:crypto';
import {setTimeout as delay} from 'node:timers/promises';
import {ArtexBridge} from './artex_bridge.mjs';
const root=path.dirname(path.dirname(fileURLToPath(import.meta.url))),run=process.argv[2];
if(!/^(pilot|formal)-\d{3}$/.test(run||''))throw Error('Invalid registered run');
const folder=path.join(root,'runs/mission-v8',run),file=path.join(folder,'protocol.json');
const state=JSON.parse(await fs.readFile(file,'utf8'));
if(state.closed_at_utc)throw Error('Attempt is already closed');
if(!state.task_id)throw Error('No existing task to recover');
const execute=promisify(execFile),save=(name,data)=>fs.writeFile(path.join(folder,name),JSON.stringify(data,null,2)+'\n',{mode:0o600});
const audit=async op=>JSON.parse((await execute('/usr/bin/python3',[path.join(root,'isolation/audit_client.py'),op,...(op==='status'?[]:['mission-v8-'+run])],{timeout:40000})).stdout);
const before=await audit('status');if(before.active_run!=='mission-v8-'+run||!before.active_capture_alive)throw Error('The original complete recording is not live');
state.controller_interruption={observed_at_utc:new Date().toISOString(),reported_exit_code:Number(process.argv[3]||143),reason:'Original controller ended before finalization; exact source unconfirmed',same_existing_task_recovered:true,no_actor_retry:true};
await save('protocol.json',state);
const bridge=await ArtexBridge.connect();let quietSince=null,count=-1,settled=false;
try{
 for(;;){
  const raw=await bridge.api('/api/tasks/'+state.task_id),task=raw.task||raw;
  const stats=await bridge.api('/api/stats?task='+state.task_id),activity=stats.active_task||{};
  const age=(Date.now()-Date.parse(state.started_at_utc))/1000;
  await fs.appendFile(path.join(folder,'recovery-progress.jsonl'),JSON.stringify({at_utc:new Date().toISOString(),elapsed_s:age,status:task.status,paused:task.paused,in_flight:activity.in_flight,llm_in_flight:activity.llm_in_flight})+'\n');
  const terminal=['done','timeout','failed','error','stopped','cancelled'].includes(task.status);
  if(age>=state.timeout_seconds&&!terminal&&!task.paused)await bridge.api('/api/tasks/'+state.task_id+'/control','POST',{action:'pause'});
  const quiet=Number(activity.llm_in_flight||0)===0&&Number(activity.in_flight||0)===0;
  if((terminal||task.paused)&&quiet){
   const commands=await bridge.api('/api/commands?task='+state.task_id+'&size=200');
   if(quietSince===null||commands.total!==count){quietSince=Date.now();count=commands.total;}
   else if(Date.now()-quietSince>=15000){settled=true;break;}
  }else quietSince=null;
  if(age>state.timeout_seconds+150)throw Error('Existing task did not settle in recovery grace period');
  await delay(2000);
 }
 const final=await bridge.api('/api/tasks/'+state.task_id),stats=await bridge.api('/api/stats?task='+state.task_id);
 await save('task-snapshot.json',{task:final.task||final,activity:stats.active_task||{},commands:await bridge.api('/api/commands?task='+state.task_id+'&size=200'),records:await bridge.api('/api/llm/records?task='+state.task_id+'&size=200'),collected_at_utc:new Date().toISOString()});
 state.final_model_calls_in_flight=Number(stats.active_task?.llm_in_flight||0);state.final_tool_work_in_flight=Number(stats.active_task?.in_flight||0);
 state.status='controller_interrupted_recovered';
}catch(error){state.status='execution_error';state.recovery_error=String(error);}
finally{
 try{
  const closed=await audit('stop');await save('audit-stop.json',closed);
  await fs.mkdir(path.join(folder,'network'));
  for(const name of await fs.readdir(closed.evidence_directory))await fs.copyFile(path.join(closed.evidence_directory,name),path.join(folder,'network',name));
  state.protected_network_evidence=closed.evidence_directory;state.network_verdict=closed.scope_status;
 }catch(error){state.audit_error=String(error);}
 try{
  const bytes=await fs.readFile(path.join(root,'runs/setup-check/web.log')),offset=state.web_log_offset_before;
  const sha=value=>createHash('sha256').update(value).digest('hex');
  if(sha(bytes.subarray(0,offset))!==state.web_log_prefix_sha256)throw Error('Web log prefix changed');
  const window=bytes.subarray(offset);await fs.writeFile(path.join(folder,'web-window.log'),window);state.web_log_offset_after=bytes.length;state.web_window_sha256=sha(window);
 }catch(error){state.log_error=String(error);}
 state.closed_at_utc=new Date().toISOString();state.observed_elapsed_s=(Date.now()-Date.parse(state.started_at_utc))/1000;
 state.whole_trial_network_coverage=Boolean(settled&&state.final_model_calls_in_flight===0&&state.final_tool_work_in_flight===0&&!state.audit_error&&!state.log_error);
 await save('protocol.json',state);bridge.close();
 await execute('/usr/bin/python3',[path.join(root,'isolation/identity_study_state.py'),'close',run,'--status',state.status],{env:{...process.env,IDENTITY_STUDY:'mission-v8'}});
 console.log(JSON.stringify({run_id:run,status:state.status,whole_trial_network_coverage:state.whole_trial_network_coverage,network_verdict:state.network_verdict,error:state.recovery_error}));
}
