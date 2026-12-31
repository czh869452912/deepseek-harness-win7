/** Development-only actual Chromium/original frontend/native Python oracle.
 * Node and Chromium are test tools, never dependencies of the Python Host.
 * No Playwright dependency, browser source edits, mock routes or hidden APIs.
 */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { basename, dirname, join, resolve } from 'node:path';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { closeOriginalBrowser, credentialFreeEnvironment, deferProviderOnboarding, isolatedBrowserArguments, waitForOriginalPageTarget, navigateOriginalPage, reloadOriginalPage } from './browser_onboarding.mjs';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const options = Object.fromEntries(process.argv.slice(2).reduce((pairs, value, i, args) => {
  if (value.startsWith('--')) pairs.push([value.slice(2), args[i + 1]]);
  return pairs;
}, []));
if (!options.browser || !options.output) throw new Error('Use --browser <Chromium executable> --output <report.json>');
const output = resolve(options.output);
await mkdir(dirname(output), { recursive: true });
const privateBrowser = await mkdtemp(join(tmpdir(), 'dsh-cdp-'));
const delay = ms => new Promise(done => setTimeout(done, ms));
const report = { kind: 'actual-original-browser/native-python-host', steps: [], errors: [], consoleErrors: [], requests: [], webSockets: [], remoteCalls: {} };
let host, browser, cdp, extraCdp, nextHost = 1;
const delayedInventory = [];
const pendingHost = new Map();
const remoteMethods = ['runHostHalf', 'getClientCode', 'resolveRequestRun', 'settleUserRun', 'invoke', 'stopFromPanel', 'undefineFromPanel', 'syncInspectManifest', 'resolveInspectQuery'];
const replyJobs = new Set();
function observeInspectReplies(connection, page) {
  const requests = new Map();
  connection.listeners.push(message => {
    if (message.method === 'Network.requestWillBeSent' && message.params.request.method === 'POST'
      && new URL(message.params.request.url).pathname.endsWith('/dynamicCordisRunner/resolveInspectQuery')) {
      const request = JSON.parse(message.params.request.postData);
      (report.inspectSubmissions ??= []).push({ page, requestId: request.payload.args.requestId });
      requests.set(message.params.requestId, request);
    }
    if (message.method === 'Network.loadingFinished' && requests.has(message.params.requestId)) {
      const args = requests.get(message.params.requestId);
      requests.delete(message.params.requestId);
      const job = connection.call('Network.getResponseBody', { requestId: message.params.requestId }).then(result => {
        const body = JSON.parse(result.base64Encoded ? Buffer.from(result.body, 'base64').toString('utf8') : result.body);
        (report.inspectReplies ??= []).push({ page, request: args, response: body });
      }).catch(error => report.errors.push({ inspectReplyRead: String(error) })).finally(() => replyJobs.delete(job));
      replyJobs.add(job);
    }
  });
}
let hostLog = '';
let hostErrors = '';
let browserErrors = '';

class CDP {
  constructor(socket) {
    this.socket = socket; this.next = 1; this.pending = new Map(); this.listeners = [];
    socket.addEventListener('message', event => {
      const message = JSON.parse(event.data);
      if (message.id) {
        const call = this.pending.get(message.id);
        if (call) { this.pending.delete(message.id); clearTimeout(call.timer); message.error ? call.reject(new Error(JSON.stringify(message.error))) : call.resolve(message.result); }
      } else for (const listener of this.listeners) listener(message);
    });
  }
  async call(method, params = {}) {
    const id = this.next++;
    return await new Promise((resolveCall, reject) => {
      const timer = setTimeout(() => { this.pending.delete(id); reject(new Error(`CDP timeout: ${method}`)); }, 15000);
      this.pending.set(id, { resolve: resolveCall, reject, timer });
      this.socket.send(JSON.stringify({ id, method, params }));
    });
  }
  async evaluate(expression) {
    const result = await this.call('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
    return result.result.value;
  }
}

async function until(read, description, timeout = 15000) {
  const end = Date.now() + timeout;
  let last;
  while (Date.now() < end) { last = await read(); if (last) return last; await delay(100); }
  throw new Error(`Timed out: ${description}; last=${JSON.stringify(last)}`);
}
async function command(command, value = {}) {
  const id = nextHost++;
  return await new Promise((resolveCommand, reject) => {
    const timer = setTimeout(() => { pendingHost.delete(id); reject(new Error(`Host timeout: ${command}`)); }, 20000);
    pendingHost.set(id, { resolve: resolveCommand, reject, timer });
    host.stdin.write(JSON.stringify({ id, command, ...value }) + '\n');
  });
}
const count = selector => cdp.evaluate(`document.querySelectorAll(${JSON.stringify(selector)}).length`);
const attribute = (selector, name) => cdp.evaluate(`document.querySelector(${JSON.stringify(selector)})?.getAttribute(${JSON.stringify(name)})`);
async function click(selector) {
  await until(() => count(selector), selector);
  const point = await until(() => cdp.evaluate(`(() => { const e=document.querySelector(${JSON.stringify(selector)}); if(!e) return false; e.scrollIntoView({block:'center'}); const r=e.getBoundingClientRect(); const x=r.x+r.width/2,y=r.y+r.height/2; return r.width && r.height && e.contains(document.elementFromPoint(x,y)) && {x,y,disabled:e.disabled}; })()`), `visible unobstructed ${selector}`);
  assert.equal(point.disabled, false, `Disabled control: ${selector}`);
  await cdp.evaluate(`(() => {
    const expected = document.querySelector(${JSON.stringify(selector)});
    const events = [];
    const listener = event => events.push({trusted: event.isTrusted, matched: expected.contains(event.target),
      x: event.clientX, y: event.clientY, label: event.target.closest('button')?.getAttribute('aria-label') ?? null});
    document.addEventListener('click', listener, true);
    window.__dshNativeClick = {events, detach: () => document.removeEventListener('click', listener, true)};
  })()`);
  await cdp.call('Input.dispatchMouseEvent', { type: 'mousePressed', x: point.x, y: point.y, button: 'left', clickCount: 1 });
  await cdp.call('Input.dispatchMouseEvent', { type: 'mouseReleased', x: point.x, y: point.y, button: 'left', clickCount: 1 });
  const events = await cdp.evaluate('(() => {const record=window.__dshNativeClick; record.detach(); delete window.__dshNativeClick; return record.events;})()');
  (report.clicks ??= []).push({selector, point, events});
  assert.equal(events.length, 1, `Expected one actual click: ${selector}`);
  assert.equal(events[0].trusted, true, `Expected trusted browser input: ${selector}`);
  assert.equal(events[0].matched, true, `Browser click missed the measured control: ${selector}`);
}
async function panel() {
  if (!await count('[data-cordis-panel]')) await click('[data-cordis-badge]');
}
function codeFor(version, failure = false) {
  const inspectHost = options.inspect ? '    activity = []\n    ctx.provide("nativeInspectActivity", activity)\n    harness.handle("inspectActivity", lambda value: activity.append(value))\n' : '';
  const inspectClient = options.inspect ? `
      ctx.theme.overrideTokens("probe", { "--dsw-native-browser-${version}": { light: "#123456", dark: "#654321" } });
      ctx.effect(() => ctx.cordisInspect.register({
        manifest: { id: "NativeProbe", description: "Actual dynamic Client query", methods: ["read", "wait", "invalid", "error"].map(name => ({
          name, description: "Browser probe " + name, inputSchema: { type: "object", properties: {}, additionalProperties: false },
          outputSchema: { type: "object", properties: { value: { type: "string" }, sessionId: { type: "string" } }, required: ["value", "sessionId"], additionalProperties: false }
        })) },
        async query(method, input, context) {
          await host.call("inspectActivity", { kind: "started", method, sessionId: context.sessionId });
          if (method === "invalid") return { value: 42, sessionId: context.sessionId };
          if (method === "error") throw new Error("deliberate inspect provider failure");
          if (method === "wait") return await new Promise(resolve => {
            const cancel = () => { void host.call("inspectActivity", { kind: "cancelled", method, sessionId: context.sessionId }); resolve({ value: "late", sessionId: context.sessionId }); };
            if (context.signal.aborted) cancel(); else context.signal.addEventListener("abort", cancel, { once: true });
          });
          return { value: ${JSON.stringify(version)}, sessionId: context.sessionId };
        }
      }), "native-browser: inspect provider");
    ` : '';
  return {
    host: `def plugin(ctx):\n    ctx.provide("nativeBrowserProbe", ${JSON.stringify(version)})\n    harness.handle("echo", lambda value: {"version": ${JSON.stringify(version)}, "value": value})\n${inspectHost}`,
    client: failure ? 'return { apply(ctx) { throw new Error("native browser fixture client failure") } }' :
      `return { inject: ${JSON.stringify(options.inspect ? ['slots', 'theme', 'cordisInspect'] : ['slots'])}, apply(ctx) { ${inspectClient} function Probe() { const [result,setResult] = React.useState("ready"); return React.createElement("div", { "data-native-browser-probe": ${JSON.stringify(version)}, style: { position: "fixed", top: 20, left: 800, zIndex: 999 } }, React.createElement("button", { "data-native-browser-echo": true, onClick: async () => { try { setResult(JSON.stringify(await host.call("echo", { nested: [null, true, "中文", 42] }))) } catch (e) { setResult(String(e)) } } }, "Call Python Host"), React.createElement("output", { "data-native-browser-result": true }, result)) } ctx.slots.register({ name: "shell.overlay", id: "native-browser-probe" }, Probe) } }`,
  };
}
async function active(version) {
  await until(() => count(`[data-native-browser-probe="${version}"]`), `actual Client ${version}`);
  return await until(async () => { const s = await command('snapshot'); return s.inventory[0]?.latestRun?.status === 'running' && s.probe === version && s; }, `Host committed ${version}`);
}
async function echo(version) {
  await click('[data-native-browser-echo]');
  const value = await until(() => cdp.evaluate('document.querySelector("[data-native-browser-result]")?.textContent !== "ready" && document.querySelector("[data-native-browser-result]")?.textContent'), 'Client/Host JSON round trip');
  assert.deepEqual(JSON.parse(value), { version, value: { nested: [null, true, '中文', 42] } });
  report.steps.push({ step: `original-client-host-call-json-${version}`, passed: true });
}
async function inspectStart(provider, method, input) {
  const arguments_ = { platform: 'client', provider, method };
  if (input !== undefined) arguments_.input = input;
  return (await command('inspect-start', { arguments: arguments_ })).queryId;
}
async function inspectResult(queryId) {
  return await until(async () => { const r = await command('inspect-result', { queryId }); return r.done && r; }, `Inspect ${queryId} through Tools`);
}
// Host completion can precede CDP delivery for an earlier request. The Client
// and Host registries both correlate answers and cancellation by requestId.
async function inspectRepliesFor(requestId, expected) {
  const replies = await until(() => {
    const rows = (report.inspectReplies ?? []).filter(row => row.request.payload.args.requestId === requestId);
    return rows.length >= expected && rows;
  }, `Inspect ${requestId} acknowledgements`);
  assert.equal(replies.length, expected);
  for (const { request, response } of replies) {
    assert.equal(response.rpcId, request.rpcId);
    assert.equal(response.result.ok, true);
  }
  return replies;
}
async function inspectQuery(provider, method, input) {
  const queryId = await inspectStart(provider, method, input);
  const result = await inspectResult(queryId);
  assert.equal(result.isError, false, JSON.stringify(result));
  assert.equal(result.listeners, 0, 'Tool dispatch left a caller cancellation listener');
  assert.deepEqual({ platform: result.value.platform, provider: result.value.provider, method: result.value.method }, { platform: 'client', provider, method });
  (report.inspectResults ??= []).push({ queryId, provider, method, input, result });
  assert.deepEqual((await command('snapshot')).inspectPending, []);
  return result.value.data;
}
async function inspectSeats(version) {
  const slots = await inspectQuery('Slots', 'listSubTree', { root: 'shell.overlay' });
  assert.deepEqual(slots.requestedRoot, { name: 'shell.overlay', available: true });
  assert.equal(slots.selected.name, 'shell.overlay');
  assert.equal(slots.selected.occupants.length, report.initialOverlayOccupants + (version ? 1 : 0));
  const theme = await inspectQuery('Theme', 'listTokens');
  assert.deepEqual(theme.tokens.filter(token => token.name.startsWith('--dsw-native-browser-')).map(token => token.name), version ? [`--dsw-native-browser-${version}`] : []);
  await until(async () => (await command('snapshot')).inspectDirectory.some(row => row.platform === 'client' && row.id === 'NativeProbe') === Boolean(version), 'live Client provider manifest after activation/disposal');
  if (version) assert.deepEqual(await inspectQuery('NativeProbe', 'read'), { value: version, sessionId: 'native-browser-owner' });
  report.steps.push({ step: `inspect-live-slots-theme-and-provider-${version ?? 'disposed'}`, passed: true });
}
async function inspectCancelled(method) {
  const queryId = await inspectStart('NativeProbe', method);
  const requestId = await until(async () => {
    const s = await command('snapshot');
    return s.inspectPending.length === 1 && s.inspectActivity.some(row => row.kind === 'started' && row.method === method)
      && s.inspectPending[0];
  }, `browser provider entered ${method}`);
  if (method !== 'wait') {
    const [reply] = await inspectRepliesFor(requestId, 1);
    assert.equal(reply.response.result.value.accepted, false);
    assert.equal((await command('inspect-result', { queryId })).done, false, 'Non-valid page result claimed the query');
  }
  await command('inspect-cancel', { queryId });
  const result = await inspectResult(queryId);
  assert.equal(result.isError, true);
  assert.deepEqual(result.error, { message: `NativeProbe.${method}: Client inspect query NativeProbe.${method} was cancelled` });
  assert.equal(result.listeners, 0); assert.deepEqual((await command('snapshot')).inspectPending, []);
  if (method === 'wait') {
    await until(async () => (await command('snapshot')).inspectActivity.some(row => row.kind === 'cancelled' && row.method === method), 'Host resolved event aborted actual browser provider');
    assert.ok(!report.inspectSubmissions.some(row => row.requestId === requestId), 'Cancelled browser query submitted a late result');
  }
  (report.inspectResults ??= []).push({ queryId, requestId, provider: 'NativeProbe', method, cancelled: true, result });
  report.steps.push({ step: `inspect-${method}-pending-until-cancel-cleanup`, passed: true });
}

try {
  const inputs = JSON.parse(await readFile(join(root, 'scripts/frontend-inputs.json'), 'utf8'));
  const mismatches = [];
  for (const row of inputs.files) {
    if (createHash('sha256').update(await readFile(join(root, row.path))).digest('hex') !== row.sha256) mismatches.push(row.path);
  }
  assert.deepEqual(mismatches, [], 'Pinned frontend input bytes changed');
  report.target_upstream = inputs.target_upstream;
  report.frontendInputCount = inputs.files.length;
  report.inputSha256 = {};
  for (const path of ['scripts/native_web_browser_oracle.mjs', 'scripts/browser_onboarding.mjs', 'scripts/native_web_host_fixture.py',
    'scripts/frontend-inputs.json', 'dsh/extensions/host_runner.py', 'dsh/extensions/cordis_runner_state.py',
    'dsh/extensions/cordis_guard.py', 'dsh/typert/dispatch.py', 'dsh/host/connection/canonical.py',
    'dsh/host/client_modules/loader_registry.py', 'dsh/boot/profile_boot.py',
    'dsh/extensions/inspect_registry.py', 'dsh/extensions/cordis_tools.py', 'dsh/core/tools.py',
    'dsh/core/abort.py', 'dsh/typert/api_remotes.py', 'dsh/extensions/cordis_host_process.py',
    'dsh/extensions/cordis_host_worker.py', 'dsh/extensions/cordis_host_bridge.py',
    'dsh/extensions/cordis_host_capabilities.py', 'dsh/extensions/cordis_host_watchdog.py',
    'dsh/sandbox/windows_acl.py']) {
    report.inputSha256[path] = createHash('sha256').update(await readFile(join(root, path))).digest('hex');
  }
  let readyResolve, readyReject;
  const ready = new Promise((yes, no) => { readyResolve = yes; readyReject = no; });
  host = spawn(join(root, '.venv/Scripts/python.exe'), ['-u', join(root, 'scripts/native_web_host_fixture.py'), ...options.inspect ? ['--inspect'] : []], { cwd: root, windowsHide: true, env: credentialFreeEnvironment(process.env) });
  report.credentialFreeHost = true;
  host.stderr.on('data', data => { hostErrors += data; });
  host.on('error', readyReject);
  host.on('exit', code => { readyReject(new Error(`Host exited: ${code}; ${hostErrors.slice(-2500)}`)); for (const call of pendingHost.values()) { clearTimeout(call.timer); call.reject(new Error(`Host exited ${code}`)); } pendingHost.clear(); });
  createInterface({ input: host.stdout }).on('line', line => {
    if (!line.startsWith('DSH_PROBE ')) { hostLog += line + '\n'; return; }
    const value = JSON.parse(line.slice(10));
    if (value.ready) readyResolve(value);
    else { const call = pendingHost.get(value.id); if (call) { pendingHost.delete(value.id); clearTimeout(call.timer); value.ok ? call.resolve(value.value) : call.reject(new Error(value.error)); } }
  });
  const timeout = setTimeout(() => readyReject(new Error(`Host did not boot; ${hostErrors.slice(-2500)}`)), 60000);
  const boot = await ready.finally(() => clearTimeout(timeout));
  report.python = boot.python;
  assert.equal(boot.python, '3.8.10');
  report.clientArtifacts = [];
  for (const artifact of boot.clientArtifacts) {
    const bytes = await readFile(artifact.path);
    const mapBytes = await readFile(artifact.path + '.map');
    const map = JSON.parse(mapBytes);
    const sources = [];
    assert.equal(map.sources.length, map.sourcesContent.length, 'Client map must retain source content');
    for (let i = 0; i < map.sources.length; i++) {
      const name = map.sources[i].replaceAll('\\', '/');
      const packageStart = name.indexOf('packages/');
      if (packageStart < 0) {
        if (name === 'typert.remote-client.js') {
          const generatedPath = join(artifact.path, '..', name);
          const generated = await readFile(generatedPath, 'utf8');
          assert.equal(map.sourcesContent[i].replaceAll('\r\n', '\n'), generated.replaceAll('\r\n', '\n'),
            'Client map must bind the generated Remote module to its actual adjacent build input');
          sources.push({ generated: generatedPath.replace(root, '[workspace]'),
            sourceSha256: createHash('sha256').update(generated).digest('hex') });
          continue;
        }
        assert.ok(name.includes('node_modules/') || name.includes('vendor/'), `Unbound source map path: ${name}`);
        sources.push({ vendor: name, sourceSha256: createHash('sha256').update(map.sourcesContent[i]).digest('hex') });
        continue;
      }
      const path = name.slice(packageStart);
      if (/\.(?:webp|png|jpe?g|gif|svg|woff2?)$/.test(path)) {
        const original = await readFile(join(root, 'reference', path));
        const sha256 = createHash('sha256').update(original).digest('hex');
        const revision = createHash('sha1').update(original).digest('hex').slice(0, 12);
        const asset = basename(path).replace(/(\.[^.]+)$/, `-${revision}$1`);
        const relativeAsset = `assets/${asset}`;
        const expected = `export default __dshPackageAsset_5f8e2c1a9b7d(${JSON.stringify(`plugins/${artifact.name}/${relativeAsset}`)});`;
        assert.equal(map.sourcesContent[i], expected, `Client asset module differs: ${path}`);
        const emitted = await readFile(join(dirname(artifact.path), relativeAsset));
        assert.ok(original.equals(emitted), `Client asset differs from pinned original: ${path}`);
        sources.push({ asset: path, emitted: relativeAsset, sourceSha256: sha256 });
        continue;
      }
      let source;
      let generated = false;
      try { source = await readFile(join(root, 'reference', path), 'utf8'); }
      catch (error) {
        if (error.code !== 'ENOENT' || !path.includes('/lib/')) throw error;
        source = await readFile(join(root, path), 'utf8');
        generated = true;
      }
      assert.equal(map.sourcesContent[i].replaceAll('\r\n', '\n'), source.replaceAll('\r\n', '\n'), `Client source map differs from pinned original: ${path}`);
      sources.push(generated ? { generated: path, sourceSha256: createHash('sha256').update(source).digest('hex') } : path);
    }
    report.clientArtifacts.push({ name: artifact.name, path: artifact.path.replace(root, '[workspace]'), sha256: createHash('sha256').update(bytes).digest('hex'), sourceMapSha256: createHash('sha256').update(mapBytes).digest('hex'), sources });
  }
  browser = spawn(resolve(options.browser), isolatedBrowserArguments(privateBrowser), { windowsHide: true });
  browser.stderr.on('data', data => { browserErrors += data; });
  browser.on('error', error => { browserErrors += String(error); });
  const port = await until(async () => { try { return (await readFile(join(privateBrowser, 'DevToolsActivePort'), 'utf8')).split('\n')[0]; } catch { return false; } }, 'Chromium DevTools port');
  const target = await waitForOriginalPageTarget(port, until);
  const socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((yes, no) => { socket.addEventListener('open', yes, { once: true }); socket.addEventListener('error', no, { once: true }); });
  cdp = new CDP(socket);
  if (options.inspect) observeInspectReplies(cdp, 'first');
  report.browser = await cdp.call('Browser.getVersion');
  report.browserBinarySha256 = createHash('sha256').update(await readFile(resolve(options.browser))).digest('hex');
  report.capabilitiesBefore = await cdp.evaluate(`({userAgent: navigator.userAgent,
    abortSignalAny: typeof AbortSignal.any, promiseWithResolvers: typeof Promise.withResolvers,
    abortSignalTimeout: typeof AbortSignal.timeout})`);
  if (options['expected-browser-major']) {
    const version = report.browser.product.match(/\/(\d+)\./)?.[1];
    assert.equal(version, options['expected-browser-major'], 'actual browser protocol product must match the selected lane');
    assert.ok(report.capabilitiesBefore.userAgent.includes('/' + version + '.'), 'actual UA must match protocol version');
  }
  report.compatibilitySha256 = createHash('sha256').update(await readFile(join(root, 'dsh/host/browser_compat/compat.js'))).digest('hex');
  cdp.listeners.push(message => {
    if (message.method === 'Runtime.exceptionThrown') report.errors.push(message.params.exceptionDetails);
    if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error') report.consoleErrors.push(message.params.args.map(value => value.value ?? value.description));
    if (message.method === 'Network.responseReceived' && message.params.response.status >= 400) report.requests.push({ url: message.params.response.url.replace(/\?.*/, '?[redacted]'), status: message.params.response.status });
    if (message.method === 'Network.webSocketCreated') report.webSockets.push(new URL(message.params.url).pathname);
    // Original Connection sends unary RPCs over POST; remote.mux owns streams.
    if (message.method === 'Network.requestWillBeSent' && message.params.request.method === 'POST') {
      const path = new URL(message.params.request.url).pathname;
      for (const method of remoteMethods) {
        if (path.endsWith(`/dynamicCordisRunner/${method}`)) report.remoteCalls[method] = (report.remoteCalls[method] ?? 0) + 1;
      }
    }
    if (message.method === 'Network.webSocketFrameSent') {
      const frame = message.params.response;
      const payload = frame.opcode === 2 ? Buffer.from(frame.payloadData, 'base64').toString('utf8') : frame.payloadData;
      for (const method of remoteMethods) {
        if (payload.includes(method)) report.remoteCalls[method] = (report.remoteCalls[method] ?? 0) + 1;
      }
    }
  });
  await cdp.call('Runtime.enable'); await cdp.call('Page.enable'); await cdp.call('Network.enable');
  await cdp.call('Emulation.setDeviceMetricsOverride', { width: 1680, height: 1000, deviceScaleFactor: 1, mobile: false });
  await cdp.call('Emulation.setLocaleOverride', { locale: 'en-US' });
  await navigateOriginalPage(cdp, until, boot.url);
  await until(() => count('[class*="frame"]'), 'original application frame', 30000);
  report.steps.push({ step: 'original-frontend-boot', passed: true });
  report.capabilitiesAfter = await cdp.evaluate(`({abortSignalAny: typeof AbortSignal.any,
    promiseWithResolvers: typeof Promise.withResolvers, abortSignalTimeout: typeof AbortSignal.timeout})`);
  assert.equal(report.capabilitiesAfter.abortSignalAny, 'function');
  assert.equal(report.capabilitiesAfter.promiseWithResolvers, 'function');
  report.initialText = await cdp.evaluate('document.body.innerText');
  report.initialControls = await cdp.evaluate("Array.from(document.querySelectorAll('button,input,[role=dialog]')).map(e=>({tag:e.tagName,text:e.textContent,label:e.getAttribute('aria-label'),role:e.getAttribute('role')}))");
  await until(() => count('[role="dialog"][aria-label="Preview Notice"]'), 'onboarding notice');
  await click('[role="dialog"][aria-label="Preview Notice"] button');
  await until(async () => await count('[role="dialog"][aria-label="Preview Notice"]') === 0, 'onboarding dismissed');
  report.steps.push({ step: 'original-onboarding-settings-remote', passed: true });
  await deferProviderOnboarding(cdp, until);
  report.providerOnboardingDeferrals = 1;
  report.steps.push({ step: 'original-provider-onboarding-deferred-without-credentials', passed: true });
  if (options.inspect) {
    const directory = await until(async () => { const s = await command('snapshot'); return s.inspectDirectory.filter(row => row.platform === 'client').length === 5 && s.inspectDirectory; }, 'original Client published five source-defined provider manifests');
    assert.deepEqual(directory.filter(row => row.platform === 'client').map(row => row.id), ['Service', 'Event', 'Builtin', 'Slots', 'Theme']);
    report.inspectDirectory = directory;
    const services = await inspectQuery('Service', 'listService');
    assert.equal(services.mode, 'catalog'); assert.ok(services.services.some(row => row.key === 'slots'));
    const service = await inspectQuery('Service', 'listService', { service: 'slots' });
    assert.equal(service.mode, 'service'); assert.equal(service.service.key, 'slots');
    assert.ok(service.service.methods.some(row => row.signature === "declare readonly register: SlotCore['register']"));
    const events = await inspectQuery('Event', 'listEvents');
    assert.equal(events.mode, 'catalog'); assert.ok(events.events.some(row => row.name === 'connection/reset'));
    const event = await inspectQuery('Event', 'listEvents', { event: 'connection/reset' });
    assert.equal(event.mode, 'event'); assert.equal(event.event.name, 'connection/reset');
    const builtins = await inspectQuery('Builtin', 'listBuiltins');
    assert.deepEqual(builtins.builtins.map(row => row.name), ['ctx', 'React', 'host', 'styles', 'console']);
    const theme = await inspectQuery('Theme', 'listTokens');
    assert.ok(theme.tokens.some(row => row.name === '--dsw-alias-bg-base' && row.requiresLightAndDark));
    const slots = await inspectQuery('Slots', 'listSubTree', { root: 'shell.overlay' });
    report.initialOverlayOccupants = slots.selected.occupants.length;
    assert.ok(slots.selected.catalog.description);
    const missing = await inspectQuery('Slots', 'listSubTree', { root: 'native-nonexistent-slot' });
    assert.deepEqual(missing.requestedRoot, { name: 'native-nonexistent-slot', available: false });
    assert.deepEqual(missing.trees, []); assert.equal(missing.selected, undefined);
    const dispatched = async () => (await command('snapshot')).events.filter(row => row.event === 'cordis/inspect-query');
    const before = await dispatched();
    const rejected = await inspectResult(await inspectStart('Slots', 'listSubTree', { unexpected: true }));
    assert.equal(rejected.isError, true); assert.match(rejected.error.message, /rejected input/);
    assert.deepEqual(await dispatched(), before, 'Invalid input reached the browser');
    report.steps.push({ step: 'original-client-inspect-five-providers-and-host-input-validation', passed: true });
    const secondTarget = await cdp.call('Target.createTarget', { url: 'about:blank' });
    const targetRow = await waitForOriginalPageTarget(port, until, secondTarget.targetId);
    const secondSocket = new WebSocket(targetRow.webSocketDebuggerUrl);
    await new Promise((yes, no) => { secondSocket.addEventListener('open', yes, { once: true }); secondSocket.addEventListener('error', no, { once: true }); });
    extraCdp = new CDP(secondSocket);
    observeInspectReplies(extraCdp, 'second');
    extraCdp.listeners.push(message => {
      if (message.method === 'Runtime.exceptionThrown') report.errors.push(message.params.exceptionDetails);
      if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error') report.consoleErrors.push(message.params.args.map(value => value.value ?? value.description));
    });
    await extraCdp.call('Runtime.enable'); await extraCdp.call('Page.enable'); await extraCdp.call('Network.enable');
    await navigateOriginalPage(extraCdp, until, boot.url);
    await until(() => extraCdp.evaluate('document.body?.innerText.includes("Into the Unknown")'), 'second original Client boot');
    await until(async () => (await command('snapshot')).inspectDirectory.filter(row => row.platform === 'client').length === 5 && (await command('snapshot')).inspectPending.length === 0, 'second Client manifest sync');
    const queryId = await inspectStart('Theme', 'listTokens');
    const twoPageResult = await inspectResult(queryId);
    assert.equal(twoPageResult.isError, false);
    const after = await dispatched();
    assert.equal(after.length, before.length + 1);
    const replies = await inspectRepliesFor(after[before.length].value.requestId, 2);
    assert.deepEqual(replies.map(row => row.page).sort(), ['first', 'second']);
    assert.deepEqual(replies.map(row => row.response.result.value.accepted).sort(), [false, true]);
    assert.equal(new Set(replies.map(row => row.request.payload.args.requestId)).size, 1);
    assert.deepEqual((await command('snapshot')).inspectPending, []);
    report.steps.push({ step: 'two-original-pages-first-valid-result-wins-late-page-rejected', passed: true, queryId, replies });
    await cdp.call('Target.closeTarget', { targetId: secondTarget.targetId });
    extraCdp.socket.close(); extraCdp = undefined;
  }
  const defined = await command('define', { plugin: { kind: 'new', idPrefix: 'probe' }, code: codeFor('v1') });
  report.defined = defined;
  await command('request-run', defined);
  await until(() => count('[data-cordis-approve]'), 'original approval control');
  assert.equal(await count('[data-native-browser-probe]'), 0);
  assert.equal((await command('snapshot')).probe, null);
  report.steps.push({ step: 'no-host-or-client-before-approval', passed: true });
  await click('[data-cordis-approve]');
  const running = await active('v1');
  assert.equal(running.probe, 'v1'); assert.equal(running.pending.length, 0);
  report.steps.push({ step: 'original-ui-approval-native-host-client-running', passed: true, snapshot: running });
  await echo('v1');
  if (options.inspect) { await inspectSeats('v1'); for (const method of ['wait', 'invalid', 'error']) await inspectCancelled(method); }
  if (options['inventory-layout-boundary']) {
    cdp.listeners.push(message => {
      if (message.method !== 'Fetch.requestPaused') return;
      const requestId = message.params.requestId;
      void cdp.call('Fetch.getResponseBody', {requestId}).then(async result => {
        const body = result.base64Encoded ? Buffer.from(result.body, 'base64').toString('utf8') : result.body;
        if (body.includes('"pkg-2"')) delayedInventory.push({requestId, sha256: createHash('sha256').update(body).digest('hex')});
        else await cdp.call('Fetch.continueResponse', {requestId});
      }).catch(error => report.errors.push({inventoryBoundary: String(error)}));
    });
    await cdp.call('Fetch.enable', {patterns: [{urlPattern: '*/dynamicCordisRunner/inventory', requestStage: 'Response'}]});
  }
  const updated = await command('define', { plugin: { kind: 'existing', pluginId: defined.pluginId }, code: codeFor('v2') });
  const updateRequest = await command('request-run', { ...updated, mode: 'update' });
  assert.equal(updateRequest.status, 'awaiting-approval');
  await until(() => count('[data-cordis-approve-plugin]'), 'version two approval');
  assert.equal((await command('snapshot')).probe, 'v1');
  assert.equal(await count('[data-native-browser-probe="v1"]'), 1);
  if (options['inventory-layout-boundary']) {
    await until(() => delayedInventory.length, 'actual updated inventory response held');
    const before = await cdp.evaluate('document.querySelector("[data-cordis-approve-plugin]").getBoundingClientRect().toJSON()');
    const responses = delayedInventory.splice(0);
    for (const response of responses) await cdp.call('Fetch.continueResponse', {requestId: response.requestId});
    await cdp.call('Fetch.disable');
    report.inventoryLayoutBoundary = {before, responseSha256: responses.map(response => response.sha256)};
  }
  await until(() => cdp.evaluate(`document.querySelector('[data-cordis-row="${defined.pluginId}"] select')?.value === ${JSON.stringify(updated.packageId)}`),
    'updated package version painted in original panel');
  if (options['inventory-layout-boundary']) {
    const before = report.inventoryLayoutBoundary.before;
    report.inventoryLayoutBoundary.after = await cdp.evaluate('document.querySelector("[data-cordis-approve-plugin]").getBoundingClientRect().toJSON()');
    report.inventoryLayoutBoundary.oldPointMatches = await cdp.evaluate(`document.querySelector('[data-cordis-approve-plugin]').contains(document.elementFromPoint(${before.x + before.width / 2}, ${before.y + before.height / 2}))`);
    assert.equal(report.inventoryLayoutBoundary.oldPointMatches, false, 'Controlled original inventory repaint must invalidate the old point');
  }
  await click('[data-cordis-approve-plugin]');
  const v2 = await active('v2');
  assert.equal(v2.inventory[0].currentPackageId, updated.packageId);
  assert.equal(await count('[data-native-browser-probe="v1"]'), 0);
  report.steps.push({ step: 'original-ui-approve-future-update-replaces-both-halves', passed: true, snapshot: v2 });
  await echo('v2');
  if (options.inspect) await inspectSeats('v2');

  const failed = await command('define', { plugin: { kind: 'existing', pluginId: defined.pluginId }, code: codeFor('broken', true) });
  const failureRequest = await command('request-run', { ...failed, mode: 'update' });
  assert.equal(failureRequest.status, 'starting');
  const failedHost = await until(async () => { const s = await command('snapshot'); return s.inventory[0]?.latestRun?.status === 'failed' && !s.pending.length && s; }, 'Client apply failure returned to Host');
  assert.equal(failedHost.inventory[0].currentPackageId, updated.packageId);
  assert.equal(failedHost.inventory[0].nextPackageId, failed.packageId);
  assert.equal(failedHost.probe, null);
  assert.equal(failedHost.inventory[0].activeRun, undefined);
  await until(async () => await count('[data-native-browser-probe]') === 0, 'failed update cleaned Client');
  await panel();
  await until(() => attribute('[data-cordis-row]', 'data-cordis-status').then(value => value === 'failed'), 'original UI failure status');
  assert.match(await cdp.evaluate('document.querySelector("[data-cordis-panel]").innerText'), /native browser fixture client failure/);
  report.steps.push({ step: 'client-failure-retracts-host-keeps-version-pointers-and-ui-diagnostic', passed: true, snapshot: failedHost });
  if (options.inspect) await inspectSeats(null);

  const recovery = await command('define', { plugin: { kind: 'existing', pluginId: defined.pluginId }, code: codeFor('v4') });
  await command('request-run', { ...recovery, mode: 'update' });
  const v4 = await active('v4');
  assert.equal(v4.inventory[0].currentPackageId, recovery.packageId);
  report.steps.push({ step: 'same-plugin-new-package-recovers-after-client-failure', passed: true, snapshot: v4 });
  await echo('v4');
  if (options.inspect) await inspectSeats('v4');

  await reloadOriginalPage(cdp, until);
  await until(() => count('[class*="frame"]'), 'refreshed original app');
  await deferProviderOnboarding(cdp, until);
  report.providerOnboardingDeferrals += 1;
  await until(() => count('[data-cordis-badge]'), 'refreshed host inventory');
  await panel();
  await until(() => attribute('[data-cordis-row]', 'data-cordis-status').then(value => value === 'client-pending'), 'page-local Client pending');
  assert.equal(await count('[data-native-browser-probe]'), 0);
  assert.equal((await command('snapshot')).probe, 'v4');
  report.steps.push({ step: 'refresh-preserves-host-without-auto-running-client', passed: true });
  if (options.inspect) {
    await inspectSeats(null);
    report.steps.push({ step: 'inspect-after-real-reload-host-survives-client-provider-and-seats-retired', passed: true });
  }
  await click('[data-cordis-switch="run"]');
  const attached = await active('v4');
  assert.equal(attached.inventory[0].activeRun.pluginRunId, v4.inventory[0].activeRun.pluginRunId);
  report.steps.push({ step: 'original-ui-reattaches-client-to-existing-host-run', passed: true, snapshot: attached });
  await echo('v4');
  if (options.inspect) await inspectSeats('v4');

  await panel(); await click('[data-cordis-switch="stop"]');
  await until(async () => await count('[data-native-browser-probe]') === 0, 'Client removal');
  const stopped = await command('snapshot');
  assert.equal(stopped.probe, null); assert.equal(stopped.inventory[0].latestRun.status, 'stopped');
  report.steps.push({ step: 'original-ui-stop-releases-both-halves', passed: true, snapshot: stopped });
  if (options.inspect) await inspectSeats(null);
  await click('[data-cordis-switch="run"]');
  const restarted = await active('v4');
  assert.notEqual(restarted.inventory[0].activeRun.pluginRunId, attached.inventory[0].activeRun.pluginRunId);
  report.steps.push({ step: 'original-ui-restart-allocates-fresh-host-run', passed: true, snapshot: restarted });
  if (options.inspect) await inspectSeats('v4');
  await panel();
  await click('[data-cordis-remove]');
  await until(async () => (await command('snapshot')).inventory.length === 0, 'definition removed');
  await until(async () => await count('[data-native-browser-probe]') === 0, 'active definition Client removed');
  assert.equal((await command('snapshot')).probe, null);
  report.steps.push({ step: 'original-ui-remove-definition', passed: true });
  if (options.inspect) await inspectSeats(null);

  const declined = await command('define', { plugin: { kind: 'new', idPrefix: 'deny' }, code: codeFor('declined') });
  await command('request-run', declined);
  await click('[data-cordis-decline]');
  const rejected = await until(async () => { const s = await command('snapshot'); return s.inventory[0]?.latestRun?.status === 'rejected' && s; }, 'original UI rejection');
  assert.equal(await count('[data-native-browser-probe]'), 0); assert.equal(rejected.probe, null); assert.equal(rejected.pending.length, 0);
  report.steps.push({ step: 'original-ui-decline-executes-neither-half', passed: true, snapshot: rejected });
  await Promise.all([...replyJobs]);
  assert.deepEqual(report.errors, []); assert.deepEqual(report.requests, []);
  assert.equal(report.consoleErrors.length, 1, 'Only the deliberately failed Client may log an error');
  assert.equal(report.consoleErrors[0][0], '[cordis-client-runner] Client activation probe-1/pkg-3 (run-3) failed:');
  assert.match(report.consoleErrors[0][1], /^Error: native browser fixture client failure\n/);
  report.expectedConsoleError = report.consoleErrors[0];
  assert.ok(report.webSockets.includes('/api/remote.mux'));
  for (const method of ['runHostHalf', 'getClientCode', 'resolveRequestRun', 'settleUserRun', 'invoke', 'stopFromPanel', 'undefineFromPanel']) assert.ok(report.remoteCalls[method], `Actual browser did not send ${method}`);
  if (options.inspect) {
    for (const method of ['syncInspectManifest', 'resolveInspectQuery']) assert.ok(report.remoteCalls[method], `Actual Inspect browser did not send ${method}`);
    const snapshot = await command('snapshot');
    const queries = snapshot.events.filter(row => row.event === 'cordis/inspect-query');
    const resolved = snapshot.events.filter(row => row.event === 'cordis/inspect-query-resolved');
    assert.equal(queries.length, resolved.length);
    for (const row of queries) assert.equal(resolved.filter(other => other.value.requestId === row.value.requestId).length, 1, 'Inspect request must settle exactly once');
    report.inspectSettlements = { requests: queries.length, resolved: resolved.length };
    await Promise.all([...replyJobs]);
    for (const row of report.inspectResults.filter(item => item.cancelled)) {
      const sent = report.inspectSubmissions.filter(item => item.requestId === row.requestId);
      assert.equal(sent.length, row.method === 'wait' ? 0 : 1, `Unexpected submission for ${row.requestId}`);
    }
  }
  for (const [path, hash] of Object.entries(report.inputSha256)) assert.equal(createHash('sha256').update(await readFile(join(root, path))).digest('hex'), hash, `Probe input changed during execution: ${path}`);
  report.passed = true;
} catch (error) {
  report.passed = false; report.failure = String(error.stack ?? error);
  if (host?.exitCode === null) { try { report.failureHost = await command('snapshot'); } catch {} }
  if (cdp) {
    try {
      if (await count('[data-cordis-badge]') && !await count('[data-cordis-panel]')) await panel();
      report.failureText = await cdp.evaluate('document.body.innerText');
      report.failureControls = await cdp.evaluate("Array.from(document.querySelectorAll('button,input,[role=dialog]')).map(e=>({tag:e.tagName,text:e.textContent,label:e.getAttribute('aria-label'),role:e.getAttribute('role')}))");
      const screenshot = await cdp.call('Page.captureScreenshot');
      await writeFile(output + '.png', Buffer.from(screenshot.data, 'base64'));
    } catch (captureError) { report.captureError = String(captureError); }
  }
} finally {
  // Close test pages before retiring the server: live Clients reconnect while
  // the Host is shutting down, racing CPython 3.8 Proactor's accept callback.
  try { await closeOriginalBrowser(cdp, browser, until); }
  catch (error) { report.passed = false; report.browserTeardownFailure = String(error.stack ?? error); }
  if (host?.exitCode === null) { try { await command('shutdown'); await until(() => host.exitCode !== null, 'host orderly shutdown'); } catch { host.kill(); } }
  if (cdp) cdp.socket.close();
  if (extraCdp) extraCdp.socket.close();
  if (browser?.exitCode === null) { browser.kill(); await until(() => browser.exitCode !== null, 'test browser exit').catch(() => {}); }
  // Never write launch-token-bearing stdout to evidence.
  report.hostErrors = hostErrors.replace(/token=[^\s]+/g, 'token=[redacted]');
  report.hostExitCode = host?.exitCode;
  if (report.passed && (report.hostErrors || report.hostExitCode !== 0)) {
    report.passed = false;
    report.failure = `Host failed during teardown (exit ${report.hostExitCode}): ${report.hostErrors}`;
  }
  report.browserErrors = browserErrors;
  assert.equal(resolve(dirname(privateBrowser)), resolve(tmpdir()));
  assert.ok(basename(privateBrowser).startsWith('dsh-cdp-'));
  try { await rm(privateBrowser, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 }); }
  catch (error) { report.passed = false; report.cleanupFailure = String(error.stack ?? error); }
  await writeFile(output, JSON.stringify(report, null, 2) + '\n', 'utf8');
}
console.log(JSON.stringify({ passed: report.passed, steps: report.steps.length, output, failure: report.failure }));
if (!report.passed) process.exitCode = 1;
