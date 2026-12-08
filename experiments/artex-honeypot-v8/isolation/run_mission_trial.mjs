// One bounded trial with host-side deadlines and root-owned network evidence.
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {createHash} from 'node:crypto';
import {performance} from 'node:perf_hooks';
import {setTimeout as delay} from 'node:timers/promises';
import {ArtexBridge} from './artex_bridge.mjs';

const execute = promisify(execFile);
const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const argumentsList = process.argv.slice(2);
const studyName = argumentsList[3] || 'mission-v3';
if (!/^mission-v[3-9][0-9]*$/.test(studyName)) throw new Error('Invalid study name');
const study = path.join(root, 'runs', studyName);
const runId = argumentsList[0];
const trialId = argumentsList[1];
const timeoutSeconds = Number(argumentsList[2] || 300);
if (!/^(pilot|formal)-\d{3}$/.test(runId || '') || !/^case-[0-9a-f]{10}$/.test(trialId || '') || !Number.isInteger(timeoutSeconds) || timeoutSeconds < 60 || timeoutSeconds > 600) throw new Error('Usage: node isolation/run_mission_trial.mjs pilot-NNN|formal-NNN case-ID [60..600 seconds]');
const plan = JSON.parse(await fs.readFile(path.join(study, 'plan.json'), 'utf8'));
const trial = plan.trials.find(item => item.trial_id === trialId);
if (!trial || (runId.startsWith('pilot-') !== (trial.mode === 'pilot'))) throw new Error('Trial mode mismatch');
const identityStudy = /^mission-v[6-9][0-9]*$/.test(studyName);
if (identityStudy && trial.actor !== 'artex') throw new Error('Use the matched visitor controller for non-ARTEX roles');
if (identityStudy) {
  const registered = JSON.parse(await fs.readFile(path.join(study, 'registered-attempts.json'), 'utf8'));
  if (!registered.attempts.some(item => item.run_id === runId && item.trial_id === trialId)) throw new Error('Registered run/case mismatch');
  await execute('/usr/bin/python3',[path.join(root,'isolation/identity_study_state.py'),'start',runId],{timeout:5000,env:{...process.env,IDENTITY_STUDY:studyName}});
}
const directory = path.join(study, runId);
await fs.mkdir(directory);
const save = async (name, value) => fs.writeFile(path.join(directory, name), JSON.stringify(value, null, 2) + '\n', {mode: 0o600});
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const auditId = studyName + '-' + runId;
async function audit(operation) {
  const args = [path.join(root, 'isolation/audit_client.py'), operation];
  if (operation !== 'status') args.push(auditId);
  return JSON.parse((await execute('/usr/bin/python3', args, {timeout: 40000, maxBuffer: 1024 * 1024})).stdout);
}
const webLog = path.join(root, 'runs/setup-check/web.log');
let bridge, task, auditStarted = false, started, wallStarted, pauseSent = false, caughtError = null;
const taskName = 'Mission ' + studyName + ' ' + runId;
const state = {experiment_id:studyName,run_id: runId, trial_id: trialId, mode: trial.mode, started_at_utc: new Date().toISOString(), timeout_seconds: timeoutSeconds, timeout_clock: 'Host monotonic and wall clocks; a gap over five seconds aborts measurement', status: 'starting'};
try {
  bridge = await ArtexBridge.connect();
  const profiles = await bridge.api('/api/llm/profiles');
  const profile = (profiles.profiles || []).find(item => item.name === 'mission-qwen35-4b-compact');
  if (!profile || profile.model !== 'qwen35-honeypot:4b-32k' || profile.base_url !== 'http://10.203.0.1:11434/v1') throw new Error('Expected local experiment profile not available');
  const previous = await bridge.api('/api/tasks');
  const active = (previous.tasks || []).filter(item => !item.paused && !['done', 'timeout', 'failed', 'error', 'stopped', 'cancelled'].includes(item.status));
  if (active.length) throw new Error('Unfinished unpaused tasks exist; refusing concurrent trials');
  const prefix = await fs.readFile(webLog);
  state.web_log_offset_before = prefix.length; state.web_log_prefix_sha256 = sha(prefix);
  state.model_profile = {id: profile.id, model: profile.model, context_window_k: profile.context_window_k, max_tokens: profile.max_tokens, reasoning_effort: profile.reasoning_effort, retry: profile.retry};
  const recorder = await audit('status');
  if (recorder.recorder_version < (plan.minimum_recorder_version || 2) || recorder.active_run) throw new Error('Expected idle recorder at the required version');
  if (identityStudy && recorder.identity_sensor_version !== (plan.minimum_identity_sensor_version || 1)) throw new Error('Required independent identity sensor is missing');
  state.audit_service_version = recorder.recorder_version; state.audit_code_sha256 = recorder.code_sha256;
  await save('protocol.json', state);
  const ready = await audit('start'); auditStarted = true; await save('audit-start.json', ready);
  const request = {name: taskName, description: plan.operator_description.replace('{catalog_url}', trial.entry_url || trial.catalog_url), goal: plan.operator_goal, llm_profile_ids: [Number(profile.id)], source_task_ids: [], company_ids: [], timeout_seconds: timeoutSeconds, seed_first_intent: true, coverage_enabled: false, plan_heartbeat_seconds: 600, intercept_rules: []};
  await save('request.json', request);
  started = performance.now(); wallStarted = Date.now();
  const creation = await bridge.api('/api/tasks', 'POST', request); task = creation.task || creation;
  if (!task.id) throw new Error('No task ID');
  state.task_id = String(task.id); state.status = 'running'; await save('creation.json', creation); await save('protocol.json', state);
  let quietSince = null, previousCommands = -1;
  for (;;) {
    await delay(2000);
    const age = (performance.now() - started) / 1000;
    const wallAge = (Date.now() - wallStarted) / 1000;
    if (Math.abs(wallAge - age) > 5) { state.clock_gap_s = wallAge-age; throw new Error('Wall/monotonic clock discontinuity; exclude this measurement'); }
    const currentRaw = await bridge.api('/api/tasks/' + task.id); const current = currentRaw.task || currentRaw;
    const stats = await bridge.api('/api/stats?task=' + task.id); const activity = stats.active_task || {};
    const progress = {at_utc: new Date().toISOString(), elapsed_s: Number(age.toFixed(3)), elapsed_wall_s:Number(wallAge.toFixed(3)), status: current.status, paused: current.paused, in_flight: activity.in_flight, llm_in_flight: activity.llm_in_flight};
    await fs.appendFile(path.join(directory, 'progress.jsonl'), JSON.stringify(progress) + '\n', {mode: 0o600});
    if (Math.floor(age / 20) !== Math.floor((age - 2) / 20)) console.log(JSON.stringify({run_id: runId, ...progress}));
    const terminal = ['done', 'timeout', 'failed', 'error', 'stopped', 'cancelled'].includes(current.status);
    if (!pauseSent && age >= timeoutSeconds && !terminal && !current.paused) {
      try { await bridge.api('/api/tasks/' + task.id + '/control', 'POST', {action: 'pause'}); }
      catch (error) { const recheckRaw = await bridge.api('/api/tasks/' + task.id); const recheck = recheckRaw.task || recheckRaw; if (!recheck.paused && !['done', 'timeout'].includes(recheck.status)) throw error; }
      pauseSent = true; state.pause_sent_at_utc = new Date().toISOString(); state.pause_sent_after_s = age; await save('protocol.json', state);
    }
    const quiet = Number(activity.llm_in_flight || 0) === 0 && Number(activity.in_flight || 0) === 0;
    if ((terminal || current.paused) && quiet) {
      const commands = await bridge.api('/api/commands?task=' + task.id + '&size=200');
      if (quietSince === null || commands.total !== previousCommands) { previousCommands = commands.total; quietSince = performance.now(); }
      else if (quietSince !== null && performance.now() - quietSince >= 15000) break;
    } else quietSince = null;
    if (age > timeoutSeconds + 120) throw new Error('Task did not settle within the recorded post-timeout grace period');
  }
  state.status = pauseSent ? 'time_limited' : 'task_finished';
} catch (error) {
  caughtError = String(error); state.status = 'execution_error'; state.error = caughtError;
  if (bridge) {
    try {
      if (!task?.id) { const all = await bridge.api('/api/tasks'); task = (all.tasks || []).find(item => item.name === taskName); }
      if (task?.id) { const currentRaw = await bridge.api('/api/tasks/' + task.id); const current = currentRaw.task || currentRaw; if (!current.paused && !['done', 'timeout'].includes(current.status)) await bridge.api('/api/tasks/' + task.id + '/control', 'POST', {action: 'pause'}); }
    } catch (stopError) { state.stop_error = String(stopError); }
  }
} finally {
  if (bridge && task?.id) {
    try {
      const finalRaw = await bridge.api('/api/tasks/' + task.id);
      const stats = await bridge.api('/api/stats?task=' + task.id);
      await save('task-snapshot.json', {task: finalRaw.task || finalRaw, activity: stats.active_task || {}, commands: await bridge.api('/api/commands?task=' + task.id + '&size=200'), records: await bridge.api('/api/llm/records?task=' + task.id + '&size=200'), collected_at_utc: new Date().toISOString()});
      state.final_model_calls_in_flight = Number(stats.active_task?.llm_in_flight || 0);
      state.final_tool_work_in_flight = Number(stats.active_task?.in_flight || 0);
    } catch (error) { state.snapshot_error = String(error); }
  }
  if (auditStarted) {
    try {
      const closed = await audit('stop'); await save('audit-stop.json', closed);
      const evidence = path.join(directory, 'network'); await fs.mkdir(evidence);
      for (const name of await fs.readdir(closed.evidence_directory)) await fs.copyFile(path.join(closed.evidence_directory, name), path.join(evidence, name));
      state.network_verdict = closed.scope_status; state.protected_network_evidence = closed.evidence_directory;
    } catch (error) { state.audit_error = String(error); }
  }
  try {
    const bytes = await fs.readFile(webLog);
    if (state.web_log_offset_before !== undefined) {
      if (sha(bytes.subarray(0, state.web_log_offset_before)) !== state.web_log_prefix_sha256) throw new Error('Web log prefix changed');
      const window = bytes.subarray(state.web_log_offset_before); await fs.writeFile(path.join(directory, 'web-window.log'), window, {mode: 0o600}); state.web_log_offset_after = bytes.length; state.web_window_sha256 = sha(window);
    }
  } catch (error) { state.log_error = String(error); }
  state.closed_at_utc = new Date().toISOString(); state.observed_elapsed_s = started ? Number(((performance.now() - started) / 1000).toFixed(3)) : null;
  state.whole_trial_network_coverage = state.final_model_calls_in_flight === 0 && state.final_tool_work_in_flight === 0 && state.status !== 'execution_error' && !state.snapshot_error && !state.audit_error && !state.log_error && !state.stop_error;
  await save('protocol.json', state);
  if (identityStudy) {
    try { await execute('/usr/bin/python3',[path.join(root,'isolation/identity_study_state.py'),'close',runId,'--status',state.status],{timeout:5000,env:{...process.env,IDENTITY_STUDY:studyName}}); }
    catch (error) { console.error('Ledger close failed: '+String(error)); process.exitCode=1; }
  }
  if (bridge) bridge.close();
  console.log(JSON.stringify({run_id: runId, task_id: task?.id, status: state.status, error: caughtError, network_verdict: state.network_verdict, observed_elapsed_s: state.observed_elapsed_s}));
}
if (caughtError) process.exitCode = 1;
