import fs from 'node:fs';

const port = 9223;
const base = `http://127.0.0.1:${port}`;
const pages = await (await fetch(`${base}/json/list`)).json();
const page = pages.find((item) => item.type === 'page' && item.url.includes('127.0.0.1:8765'));
if (!page) throw new Error('page not found');
const ws = new WebSocket(page.webSocketDebuggerUrl);
let nextId = 1;
const pending = new Map();
const errors = [];
ws.onmessage = (event) => {
  const message = JSON.parse(event.data);
  if (message.id && pending.has(message.id)) {
    const { resolve, reject } = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) reject(new Error(JSON.stringify(message.error)));
    else resolve(message.result);
  } else if (message.method === 'Runtime.exceptionThrown') {
    errors.push(message.params.exceptionDetails.exception?.description || message.params.exceptionDetails.text);
  } else if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error') {
    errors.push(message.params.args.map((arg) => arg.value || arg.description).join(' '));
  }
};
await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const id = nextId++;
  pending.set(id, { resolve, reject });
  ws.send(JSON.stringify({ id, method, params }));
});
const evaluate = async (expression) => {
  const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
  return result.result.value;
};
await send('Runtime.enable');
await send('Page.enable');
await new Promise((resolve) => setTimeout(resolve, 2200));
for (let i = 0; i < 20; i += 1) {
  if (await evaluate("!!document.querySelector('[data-action=agent-run]')")) break;
  await new Promise((resolve) => setTimeout(resolve, 400));
}
await evaluate("document.querySelector('[data-action=agent-run]').click()");
let data = null;
for (let i = 0; i < 40; i += 1) {
  await new Promise((resolve) => setTimeout(resolve, 400));
  data = await evaluate(`(() => {
    const node = document.querySelector('.agent-answer');
    if (!node) return null;
    return {
      headline: node.querySelector('.answer-headline')?.textContent,
      steps: node.querySelectorAll('.agent-step').length,
      findings: node.querySelectorAll('.agent-finding').length,
      verification: node.querySelector('.agent-verification')?.textContent.slice(0, 80),
      text: node.textContent.slice(0, 300)
    };
  })()`);
  if (data) break;
}
const shot = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
fs.writeFileSync('data/agent-ui.png', Buffer.from(shot.data, 'base64'));
console.log(JSON.stringify({ data, errors, url: await evaluate('location.href') }, null, 2));
ws.close();
