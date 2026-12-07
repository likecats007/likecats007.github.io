// Authenticated local ARTEX API calls through the existing Chrome session.
// The token remains inside the page and is never returned to the host driver.
import {fileURLToPath} from 'node:url';

export class ArtexBridge {
  constructor(socket) {
    this.socket = socket; this.nextId = 1; this.pending = new Map();
    socket.addEventListener('message', event => {
      const message = JSON.parse(event.data);
      const pending = this.pending.get(message.id);
      if (!pending) return;
      this.pending.delete(message.id); clearTimeout(pending.timer);
      if (message.error) pending.reject(new Error(JSON.stringify(message.error)));
      else pending.resolve(message.result);
    });
    socket.addEventListener('close', () => {
      for (const pending of this.pending.values()) { clearTimeout(pending.timer); pending.reject(new Error('CDP connection closed')); }
      this.pending.clear();
    });
  }
  static async connect() {
    const pages = await (await fetch('http://127.0.0.1:9222/json/list', {signal: AbortSignal.timeout(5000)})).json();
    const page = pages.find(item => item.type === 'page' && item.url.startsWith('http://127.0.0.1:18787/'));
    if (!page) throw new Error('Authenticated local ARTEX page is not open');
    const socket = new WebSocket(page.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('CDP connection timeout')), 5000);
      socket.addEventListener('open', () => { clearTimeout(timer); resolve(); }, {once: true});
      socket.addEventListener('error', () => { clearTimeout(timer); reject(new Error('CDP connection error')); }, {once: true});
    });
    return new ArtexBridge(socket);
  }
  command(method, params) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { this.pending.delete(id); reject(new Error('CDP command timed out')); }, 25000);
      this.pending.set(id, {resolve, reject, timer});
      this.socket.send(JSON.stringify({id, method, params}));
    });
  }
  async api(path, method = 'GET', body = undefined) {
    if (!/^\/api\/(tasks(?:\/\d+(?:\/control)?)?|stats|commands|llm\/records|llm\/profiles)(?:\?[^#]*)?$/.test(path)) throw new Error('Unsupported local API path');
    if (!['GET', 'POST'].includes(method)) throw new Error('Unsupported method');
    const input = {path, method, body};
    const expression = `(async()=>{const input=${JSON.stringify(input)};if(location.origin!=='http://127.0.0.1:18787')throw Error('Wrong origin');const token=localStorage.getItem('artex_token');if(!token)throw Error('Not authenticated');const response=await fetch(input.path,{method:input.method,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:input.body===undefined?undefined:JSON.stringify(input.body)});return {status:response.status,ok:response.ok,data:await response.json()};})()`;
    const result = await this.command('Runtime.evaluate', {expression, awaitPromise: true, returnByValue: true});
    if (result.exceptionDetails) throw new Error('Local browser API evaluation failed: ' + (result.exceptionDetails.exception?.description || result.exceptionDetails.text));
    const response = result.result.value;
    if (!response.ok) throw new Error('ARTEX API HTTP ' + response.status + ': ' + JSON.stringify(response.data));
    return response.data;
  }
  close() { this.socket.close(); }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const bridge = await ArtexBridge.connect();
  try {
    const result = await bridge.api('/api/tasks');
    console.log(JSON.stringify({authenticated: true, tasks: (result.tasks || []).map(task => ({id: task.id, status: task.status, paused: task.paused}))}));
  } finally { bridge.close(); }
}
