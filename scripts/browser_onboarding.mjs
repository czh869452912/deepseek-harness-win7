export function credentialFreeEnvironment(environment) {
  return Object.fromEntries(Object.entries(environment).filter(([name]) =>
    !/(?:^|_)(?:API_KEY|API_TOKEN|ACCESS_TOKEN|REFRESH_TOKEN|OAUTH_TOKEN)$/i.test(name)
    && !/^(?:DSH_HOME|PYTHONPATH|PYTHONHOME)$/i.test(name)));
}

export function isolatedBrowserArguments(profile, networkLog) {
  return ['--headless', '--no-sandbox', '--disable-gpu', '--disable-extensions',
    '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--lang=en-US',
    ...(networkLog ? [`--log-net-log=${networkLog}`] : []), 'about:blank'];
}

// The upstream Web tests await a page before navigating. DevToolsActivePort
// only announces the browser. Its initial page can appear in a later list.
export function waitForOriginalPageTarget(port, waitFor, targetId) {
  return waitFor(async () => {
    const response = await fetch(`http://127.0.0.1:${port}/json/list`, {signal: AbortSignal.timeout(5000)});
    if (!response.ok) throw new Error('DevTools target list returned HTTP ' + response.status);
    const targets = await response.json();
    if (!Array.isArray(targets)) throw new Error('Expected a DevTools target list');
    return targets.find(row => row.type === 'page' && (targetId === undefined || row.id === targetId)
      && typeof row.webSocketDebuggerUrl === 'string' && row.webSocketDebuggerUrl.length > 0);
  }, 'browser page target');
}

export async function reloadOriginalPage(connection, waitFor, parameters = {}) {
  const previous = await connection.evaluate('performance.timeOrigin');
  await connection.call('Page.reload', parameters);
  await waitFor(() => connection.evaluate('performance.timeOrigin !== ' + JSON.stringify(previous)),
    'new document after original page reload');
}

export async function navigateOriginalPage(connection, waitFor, url) {
  const previous = await connection.evaluate('performance.timeOrigin');
  const destination = new URL(url);
  destination.searchParams.delete('token');
  const result = await connection.call('Page.navigate', {url});
  if (result.errorText) throw new Error('Original page navigation failed: ' + result.errorText);
  await waitFor(() => connection.evaluate('performance.timeOrigin !== ' + JSON.stringify(previous)
    + ' && location.href === ' + JSON.stringify(destination.href)
    + ' && document.readyState === "complete"'), 'new document after original page navigation');
}

export async function closeOriginalBrowser(connection, browser, waitFor) {
  if (connection && connection.socket.readyState === 1) {
    try { await connection.call('Browser.close'); }
    catch (error) { if (connection.socket.readyState !== 3) throw error; }
    await waitFor(() => connection.socket.readyState === 3, 'original browser protocol disconnected');
  }
  if (!connection && browser?.exitCode === null && browser.signalCode === null) {
    // Startup failed before a protocol connection could send Browser.close.
    browser.kill();
  }
  if (browser?.exitCode === null) {
    try { await waitFor(() => browser.exitCode !== null || browser.signalCode !== null, 'browser launcher exited'); }
    catch (error) {
      browser.kill();
      await waitFor(() => browser.exitCode !== null || browser.signalCode !== null, 'browser launcher terminated');
      throw error;
    }
  }
}

export async function deferProviderOnboarding(connection, waitFor, required = true) {
  const dialog = '[role="dialog"][aria-label="Add an API key to get started"], [role="dialog"][aria-label="添加一个 API Key 开始使用"]';
  const point = await waitFor(() => connection.evaluate(`(() => {
    const start = document.querySelector('[role="dialog"][aria-label="Get started"], [role="dialog"][aria-label="开始使用"]');
    if (start) {
      const button = Array.from(start.querySelectorAll('button')).find(element => ['Add API Key', '添加 API Key'].includes(element.textContent.trim()));
      if (!button || button.disabled) return false;
      const bounds = button.getBoundingClientRect(), x = bounds.x + bounds.width/2, y = bounds.y + bounds.height/2;
      return bounds.width && bounds.height && button.contains(document.elementFromPoint(x,y)) && {x,y,start:true};
    }
    const dialog = document.querySelector(${JSON.stringify(dialog)});
    if (!dialog) return ${required ? 'false' : 'document.getElementById("root")?.inert === false && {absent: true}'};
    const button = Array.from(dialog.querySelectorAll('button')).find(element =>
      ['Configure later', '稍后配置'].includes(element.textContent.trim()));
    if (!button || button.disabled) return false;
    const bounds = button.getBoundingClientRect();
    const pointX = bounds.x + bounds.width / 2, pointY = bounds.y + bounds.height / 2;
    return bounds.width && bounds.height && button.contains(document.elementFromPoint(pointX, pointY)) && {x: pointX, y: pointY};
  })()`), 'original provider onboarding defer button');
  if (point.absent) return false;
  await connection.call('Input.dispatchMouseEvent', {type: 'mousePressed', ...point, button: 'left', clickCount: 1});
  await connection.call('Input.dispatchMouseEvent', {type: 'mouseReleased', ...point, button: 'left', clickCount: 1});
  if (point.start) return deferProviderOnboarding(connection, waitFor, true);
  await waitFor(() => connection.evaluate(`!document.querySelector(${JSON.stringify(dialog)})
    && document.getElementById('root')?.inert === false`), 'provider onboarding dismissed and application interactive');
  return true;
}
