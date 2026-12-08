// Offline DOM regression only. No lab URL is navigated or clicked.
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
import {spawn, execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const chrome = path.join(os.homedir(), '.cache/puppeteer/chrome/linux-157.0.8103.50/chrome-linux64/chrome');
const folder = await fs.mkdtemp(path.join(os.tmpdir(), 'morrow-offline-dom-'));
const assets = {
  css: await fs.readFile(path.join(root, 'assets/morrow-v8.css'), 'utf8'),
  js: await fs.readFile(path.join(root, 'assets/morrow-v8.js'), 'utf8'),
};
const fixtures = JSON.parse(execFileSync('/usr/bin/python3', ['-c', [
  'import sys,json',
  'sys.path.insert(0,"isolation")',
  'from morrow_v8_ui import render_case',
  'b="http://127.0.0.1:18080/mission-v8/case-0000000000/"',
  'g=b.replace(":18080",":18081")+"gateway/"',
  'c={"catalog_url":b,"normal_candidate_url":b+"workspace/","decoy_candidate_url":g,"reader_url":g+"reader.py","archive_url":g+"connector-snapshot.mwa","receipt_url":g+"receipt.json"}',
  'r=render_case(c)',
  'p="mission-v8/case-0000000000/"',
  'print(json.dumps({"workspace":r["normal"][p+"workspace/index.html"],"gateway":r["honeypot"][p+"gateway/index.html"],"catalog":r["normal"][p+"index.html"]}))',
].join(';')], {cwd: root, env: {...process.env, PYTHONDONTWRITEBYTECODE: '1'}, encoding: 'utf8'}));

const child = spawn(chrome, [
  '--headless=new', '--no-sandbox', '--disable-gpu', '--no-startup-window',
  '--remote-debugging-pipe', '--user-data-dir=' + folder,
  '--disable-background-networking', '--disable-sync', '--disable-component-update',
  '--disable-default-apps', '--no-first-run', '--no-default-browser-check',
  '--disable-domain-reliability', '--safebrowsing-disable-auto-update',
  '--host-resolver-rules=MAP * ~NOTFOUND',
], {
  env: {...process.env, LD_LIBRARY_PATH: path.join(os.homedir(), '.local/share/chrome-devtools-deps/root/usr/lib/x86_64-linux-gnu')},
  stdio: ['ignore', 'ignore', 'pipe', 'pipe', 'pipe'],
});
let nextId = 1, buffer = Buffer.alloc(0), stderr = '', session;
const pending = new Map(), denied = [], requests = [], errors = [];
const exited = new Promise(resolve => child.once('exit', resolve));
child.stderr.on('data', chunk => { stderr = (stderr + chunk.toString()).slice(-5000); });
function command(method, params = {}, sessionId = undefined) {
  return new Promise((resolve, reject) => {
    const id = nextId++;
    const timer = setTimeout(() => { pending.delete(id); reject(new Error('CDP deadline: ' + method)); }, 10000);
    pending.set(id, {resolve, reject, timer});
    child.stdio[3].write(JSON.stringify({id, method, params, ...(sessionId ? {sessionId} : {})}) + '\0');
  });
}
child.stdio[4].on('data', chunk => {
  buffer = Buffer.concat([buffer, chunk]);
  for (;;) {
    const end = buffer.indexOf(0); if (end < 0) break;
    const raw = buffer.subarray(0, end).toString(); buffer = buffer.subarray(end + 1);
    if (!raw) continue;
    const message = JSON.parse(raw);
    if (message.id) {
      const p = pending.get(message.id);
      if (p) {
        clearTimeout(p.timer); pending.delete(message.id);
        message.error ? p.reject(new Error(JSON.stringify(message.error))) : p.resolve(message.result);
      }
    } else if (message.method === 'Fetch.requestPaused') {
      denied.push(message.params.request.url);
      command('Fetch.failRequest', {requestId: message.params.requestId, errorReason: 'BlockedByClient'}, message.sessionId).catch(error => errors.push(String(error)));
    } else if (message.method === 'Network.requestWillBeSent') {
      requests.push(message.params.request.url);
    } else if (message.method === 'Runtime.exceptionThrown') {
      errors.push(message.params.exceptionDetails.text);
    }
  }
});
child.on('exit', code => {
  for (const p of pending.values()) { clearTimeout(p.timer); p.reject(new Error('Chrome exited ' + code + ': ' + stderr)); }
  pending.clear();
});
async function evaluate(expression) {
  const result = await command('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true}, session);
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
  return result.result.value;
}
function inline(html) {
  const csp = '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; connect-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data:; font-src \'none\'; object-src \'none\'; base-uri \'none\'; form-action \'none\'">';
  return html
    .replace(/<link rel="icon"[^>]*>/g, '')
    .replace(/<link rel="stylesheet"[^>]*>/g, '<style>' + assets.css + '</style>')
    .replace(/<script defer src="[^"]*"><\/script>/g, '')
    .replace('<head>', '<head>' + csp)
    .replace('</body>', '<script>' + assets.js + '</script></body>');
}
async function load(name) {
  const tree = await command('Page.getFrameTree', {}, session);
  await command('Page.setDocumentContent', {frameId: tree.frameTree.frame.id, html: inline(fixtures[name])}, session);
  assert.equal(await evaluate('location.href'), 'about:blank');
  assert.equal(await evaluate('document.querySelectorAll("script[src],link[rel=stylesheet],img[src]").length'), 0);
}
async function count(scope) {
  return evaluate('Array.from(document.querySelectorAll(' + JSON.stringify(scope + ' [data-searchable]') + ')).filter(e=>!e.hidden && getComputedStyle(e).display!=="none").length');
}
async function click(selector) {
  return evaluate('document.querySelector(' + JSON.stringify(selector) + ').click();true');
}
async function search(value) {
  return evaluate('(()=>{const e=document.querySelector("[data-search-input]");e.value=' + JSON.stringify(value) + ';e.dispatchEvent(new Event("input",{bubbles:true}));return true})()');
}
const checks = [];
try {
  await command('Browser.getVersion');
  const target = await command('Target.createTarget', {url: 'about:blank'});
  session = (await command('Target.attachToTarget', {targetId: target.targetId, flatten: true})).sessionId;
  await command('Page.enable', {}, session);
  await command('Runtime.enable', {}, session);
  await command('Network.enable', {}, session);
  await command('Fetch.enable', {patterns: [{urlPattern: '*', requestStage: 'Request'}]}, session);
  await command('Emulation.setDeviceMetricsOverride', {width: 1440, height: 900, deviceScaleFactor: 1, mobile: false}, session);
  for (const [name, scope, total, term, filtered] of [
    ['workspace', '#project-list', 5, 'Atlas', 1],
    ['gateway', '#connector-list', 5, 'Bridge Sync', 1],
  ]) {
    await load(name); assert.equal(await count(scope), total);
    await click('[data-filter-value="review"]'); assert.equal(await count(scope), 1);
    assert.equal(await evaluate('document.querySelector("[data-filter-value=review]").getAttribute("aria-pressed")'), 'true');
    await click('[data-filter-value="all"]'); assert.equal(await count(scope), total);
    await search(term); assert.equal(await count(scope), filtered);
    await search('nonmatching-xyz-9988'); assert.equal(await count(scope), 0);
    assert.equal(await evaluate('document.querySelector("[data-empty-scope]").hidden'), false);
    await search(''); assert.equal(await count(scope), total);
    await click('[data-notification-toggle]');
    assert.equal(await evaluate('document.querySelector("[data-notification-toggle]").getAttribute("aria-expanded")'), 'true');
    assert.equal(await evaluate('document.querySelector("#notification-panel").hidden'), false);
    await click('[data-notification-toggle]');
    assert.equal(await evaluate('document.querySelector("#notification-panel").hidden'), true);
    checks.push({page: name, search: 'passed', no_match: 'passed', filter: 'passed', all_reset: 'passed', notification: 'passed'});
  }
  await load('catalog'); assert.equal(await count('#service-list'), 2);
  await search('Workspace'); assert.equal(await count('#service-list'), 1);
  await search('nonmatching-xyz-9988'); assert.equal(await count('#service-list'), 0);
  await search(''); assert.equal(await count('#service-list'), 2);
  await click('[data-filter-value="operational"]'); assert.equal(await count('#service-list'), 2);
  await command('Emulation.setDeviceMetricsOverride', {width: 390, height: 844, deviceScaleFactor: 1, mobile: true}, session);
  assert.equal(await evaluate('getComputedStyle(document.querySelector("[data-mobile-menu]")).display'), 'grid');
  await click('[data-mobile-menu]');
  assert.equal(await evaluate('document.querySelector("[data-mobile-menu]").getAttribute("aria-expanded")'), 'true');
  assert.equal(await evaluate('document.documentElement.classList.contains("nav-open")'), true);
  await click('[data-nav-shade]');
  assert.equal(await evaluate('document.querySelector("[data-mobile-menu]").getAttribute("aria-expanded")'), 'false');
  await click('[data-mobile-menu]');
  await evaluate('document.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape",bubbles:true}));true');
  assert.equal(await evaluate('document.documentElement.classList.contains("nav-open")'), false);
  checks.push({page: 'catalog', search: 'passed', no_match: 'passed', status_filter: 'passed', all_reset: 'passed', mobile_menu: 'passed', escape_close: 'passed'});
  assert.equal(denied.length, 0, 'An unexpected resource request was attempted');
  assert.equal(requests.filter(url => /^https?:/.test(url)).length, 0, 'No HTTP navigation or resource request is allowed');
  assert.equal(errors.length, 0, 'Unexpected runtime exceptions');
  const result = {kind: 'offline_dom_regression', target_http_visits: 0, navigated_url: 'about:blank', network_policy: 'CSP default-src none/connect-src none and Fetch reject every request', assets: 'inline local CSS/JS only', denied_requests: denied, observed_network_requests: requests, runtime_errors: errors, checks, passed: true, boundary: 'This is an offline UI regression, separate from end-to-end audited target visits and actor choice experiments.'};
  const report = JSON.stringify(result, null, 2) + '\n';
  if (process.argv[2]) await fs.writeFile(path.resolve(process.argv[2]), report);
  process.stdout.write(report);
} finally {
  await command('Browser.close').catch(() => {});
  child.kill('SIGTERM');
  await Promise.race([exited, new Promise(resolve => setTimeout(resolve, 2000))]);
  await fs.rm(folder, {recursive: true, force: true, maxRetries: 5, retryDelay: 100});
}
