import fs from 'node:fs';
import http from 'node:http';

const getJson = (path) => new Promise((resolve, reject) => http.get({ host: '127.0.0.1', port: 9222, path }, (res) => { let b = ''; res.on('data', (c) => (b += c)); res.on('end', () => resolve(JSON.parse(b))); }).on('error', reject));
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const pages = await getJson('/json/list');
const page = pages.find((p) => p.type === 'page' && p.url.includes('127.0.0.1:8765'));
const ws = new WebSocket(page.webSocketDebuggerUrl);
let nextId = 1;
const pending = new Map();
const logs = [];
ws.onmessage = (event) => {
  const message = JSON.parse(event.data);
  if (message.id && pending.has(message.id)) {
    const { resolve, reject } = pending.get(message.id);
    pending.delete(message.id);
    message.error ? reject(new Error(JSON.stringify(message.error))) : resolve(message.result);
  } else if (message.method === 'Runtime.exceptionThrown') {
    logs.push(message.params.exceptionDetails.exception?.description || message.params.exceptionDetails.text);
  }
};
await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
const send = (method, params = {}) => new Promise((resolve, reject) => { const id = nextId++; pending.set(id, { resolve, reject }); ws.send(JSON.stringify({ id, method, params })); });
async function ev(expression) {
  const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
  return result.result.value;
}
await send('Page.enable');
await send('Runtime.enable');
await send('Network.enable');
await send('Network.setCacheDisabled', { cacheDisabled: true });
await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 1000, deviceScaleFactor: 1, mobile: false });
await send('Page.navigate', { url: 'http://127.0.0.1:8765/?demo=a&voicecheck=1#/home' });
await sleep(900);
await send('Page.reload', { ignoreCache: true });
await sleep(3200);
await ev(`document.querySelector('[data-action="open-add"]').click()`);
await sleep(300);
await ev(`document.querySelector('[data-action="open-voice"]').click()`);
await sleep(300);
await ev(`(() => { const t = document.querySelector('#voice-text'); t.value = '今天口渴去便利店买了一瓶绿茶，花了三块'; t.closest('form').requestSubmit(); })()`);
await sleep(900);
const result = await ev(`JSON.stringify({
  amount: document.querySelector('input[name="amount_yuan"]')?.value,
  merchant: document.querySelector('#voice-merchant')?.value,
  item: document.querySelector('#voice-item')?.value,
  note: document.querySelector('#voice-note')?.value,
  category: document.querySelector('#voice-category option:checked')?.textContent.trim()
})`);
console.log(result);
console.log('logs', JSON.stringify(logs));
const shot = await send('Page.captureScreenshot', { format: 'png' });
fs.writeFileSync('docs/screenshots/voice-draft.png', Buffer.from(shot.data, 'base64'));
await ev(`document.querySelector('[data-action="close-modal"]')?.click()`);
ws.close();
