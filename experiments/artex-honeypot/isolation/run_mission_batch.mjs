import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawn, execFile} from 'node:child_process';
import {promisify} from 'node:util';
const execute = promisify(execFile);
const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const studyName=process.argv[2]||'mission-v3';
if(!/^mission-v[3-9][0-9]*$/.test(studyName))throw Error('Invalid study name');
const study = path.join(root, 'runs',studyName);
const plan = JSON.parse(await fs.readFile(path.join(study, 'plan.json'), 'utf8'));
await fs.writeFile(path.join(study, 'formal-batch-start.json'), JSON.stringify({started_at_utc:new Date().toISOString(),trial_order:plan.formal_trial_order,max_time_per_trial_s:300,model_profile_name:'mission-qwen35-4b-compact',stopping_rule:'Each predeclared case once. Stop the batch on an execution/network-verification error; never repeat a case to obtain a positive.'},null,2)+'\n',{flag:'wx',mode:0o600});
for (let index=0;index<plan.formal_trial_order.length;index++) {
  const runId='formal-'+String(index+1).padStart(3,'0');
  const code=await new Promise((resolve,reject)=>{const child=spawn(process.execPath,[path.join(root,'isolation/run_mission_trial.mjs'),runId,plan.formal_trial_order[index],'300',studyName],{cwd:root,stdio:['ignore','inherit','inherit']});child.on('error',reject);child.on('exit',resolve);});
  if(code!==0)throw Error('Batch stopped after execution error in '+runId);
  const scored=await execute('/usr/bin/python3',[path.join(root,'isolation/score_mission_run.py'),runId,'--study',studyName],{cwd:root,maxBuffer:1024*1024});
  console.log(scored.stdout.trim());
  const result=JSON.parse(await fs.readFile(path.join(study,runId,'result.json'),'utf8'));
  if(!result.eligible_network_verified_run)throw Error('Batch stopped after incomplete network evidence in '+runId);
}
await fs.writeFile(path.join(study,'formal-batch-finished.json'),JSON.stringify({completed_at_utc:new Date().toISOString(),trials:plan.formal_trial_order.length},null,2)+'\n',{flag:'wx',mode:0o600});
console.log(JSON.stringify({batch:'finished',trials:plan.formal_trial_order.length}));
