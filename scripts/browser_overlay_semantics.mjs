/** Coupled overlay and color regressions on a fresh document per scenario. */
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {join} from 'node:path';

async function paints(page) {
  await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
}

export async function checkMixedPanels(browser, script, rows) {
  const page = await browser.newPage({viewport: {width: 900, height: 600}});
  page.setDefaultTimeout(5000);
  try {
    await page.setContent(`<!doctype html><style>
      button {position:fixed;left:280px;top:52px;width:100px;height:28px}
      .panel {position:fixed;top:calc(anchor(bottom) + 5px);left:anchor(left);width:220px;height:140px}
      #plugin {left:anchor(right);top:anchor(top);width:110px}
    </style><button>Open</button><div class="panel" id="known" role="dialog" data-subagent-panel></div>`);
    await page.addScriptTag({content: script});
    await page.evaluate(() => {
      const anchor = document.querySelector('button');
      anchor.style.anchorName = '--dsh-subagents-test';
      document.querySelector('#known').style.positionAnchor = anchor.style.anchorName;
    });
    await page.waitForFunction(() => window.__dshAnchorCompatibility.localTarget);
    await page.evaluate(() => {
      const panel = document.createElement('div');
      panel.id = 'plugin';
      panel.className = 'panel';
      panel.style.positionAnchor = document.querySelector('button').style.anchorName;
      document.body.append(panel);
    });
    const check = (left, local) => page.waitForFunction(([left, local]) => {
      const state = window.__dshAnchorCompatibility;
      const node = document.querySelector('#known');
      const rect = node.getBoundingClientRect(), other = document.querySelector('#plugin').getBoundingClientRect();
      return state.localTarget === local && state.targets === (local ? 1 : 2) &&
        node.hasAttribute('data-dsh-anchor-compat') !== local &&
        rect.left === left && rect.top === 85 && other.left === left + 100 && other.top === 52;
    }, [left, local]);
    await check(280, true);
    await page.locator('button').evaluate(el => { el.style.left = '180px'; });
    await check(180, true);
    // Neither the order of targets nor the anchor name changes. Ownership
    // alone must invalidate discovery and release obsolete observers.
    await page.locator('#known').evaluate(el => el.removeAttribute('data-subagent-panel'));
    await check(180, false);
    await page.locator('#known').evaluate(el => el.setAttribute('data-subagent-panel', ''));
    await check(180, true);
    await page.locator('#plugin').evaluate(el => el.remove());
    await page.waitForFunction(() => {
      const state = window.__dshAnchorCompatibility;
      return state.localTarget && !state.active && !state.observers && !state.targets;
    });
    await paints(page);
    assert.deepEqual(await page.locator('#known').evaluate(el => {
      const {x, y} = el.getBoundingClientRect();
      return [x, y, el.dataset.dshMenuPosition, document.querySelectorAll('[data-generated-by-polyfill]').length];
    }), [180, 85, 'subagents', 0]);
    rows.push({name: 'mixed-panel-geometry-and-ownership'});
  } finally {
    await page.close();
  }
}

export async function checkOverlayPalette(browser, script, rows) {
  const page = await browser.newPage({viewport: {width: 800, height: 600}});
  page.setDefaultTimeout(5000);
  try {
    await page.setContent(`<!doctype html><style>
      :root { --pa-value-top-plugin: #ff0000 }
      .dark { --pa-value-top-plugin: #00ff00 }
      #swatch { background: color-mix(in srgb, var(--pa-value-top-plugin), #0000ff) }
      #trigger { position:fixed; top:50px; left:250px; width:100px; height:30px }
      #unknown { position:fixed; top:anchor(bottom); left:anchor(left); width:100px; height:80px }
    </style><button id="trigger">Open</button><button id="swatch">Color</button>`);
    await page.addScriptTag({content: script});
    const facts = () => page.evaluate(() => {
      const {indexedScopes, fullScans} = window[Symbol.for('deepseek-win7.host.color-mix')].current.facts;
      return {indexedScopes, fullScans};
    });
    const color = expected => page.waitForFunction(value =>
      getComputedStyle(document.querySelector('#swatch')).backgroundColor === value, expected);
    await color('rgb(128, 0, 128)');
    const indexed = {indexedScopes: true, fullScans: 0};
    assert.deepEqual(await facts(), indexed);
    for (let i = 0; i < 2; i++) {
      await page.evaluate(() => {
        const trigger = document.querySelector('#trigger');
        trigger.style.anchorName = '--unknown';
        const panel = document.createElement('div');
        panel.id = 'unknown';
        panel.style.positionAnchor = trigger.style.anchorName;
        document.body.append(panel);
      });
      await page.waitForFunction(() => {
        const rect = document.querySelector('#unknown').getBoundingClientRect();
        return window.__dshAnchorCompatibility.observers > 0 && rect.top === 80 && rect.left === 250;
      });
      await paints(page);
      assert.deepEqual(await facts(), indexed, 'private positioning properties invalidated the color index');
      await page.locator('#unknown').evaluate(node => node.remove());
      await page.waitForFunction(() => !window.__dshAnchorCompatibility.observers);
      await page.mouse.move(270, 67);
      await page.locator('#swatch').focus();
      await page.mouse.move(20, 12);
      await page.evaluate(() => document.documentElement.classList.toggle('dark'));
      await color(i === 0 ? 'rgb(0, 128, 128)' : 'rgb(128, 0, 128)');
      await paints(page);
      assert.deepEqual(await facts(), indexed);
    }
    // An external registration can change inheritance even if its name looks
    // like one of the positioning library's private custom properties.
    await page.evaluate(() => CSS.registerProperty({
      name: '--pa-value-top-plugin', syntax: '<color>', inherits: false, initialValue: '#00ff00',
    }));
    await color('rgb(0, 128, 128)');
    assert.equal((await facts()).indexedScopes, false);
    rows.push({name: 'vendor-open-close-preserves-palette-and-external-registration'});

    // Start with a clean index. Rules inside a closed shadow tree can change
    // inherited colors without being visible to document stylesheet discovery.
    await page.goto('about:blank');
    await page.setContent(`<!doctype html><style>
      body { --ink: #ff0000 }
      .sample { background: color-mix(in srgb, var(--ink), #0000ff) }
    </style><div id="plugin"><div class="sample" id="swatch"></div></div>`);
    await page.addScriptTag({content: script});
    await color('rgb(128, 0, 128)');
    assert.deepEqual(await facts(), indexed);
    await page.evaluate(() => {
      const root = document.querySelector('#plugin').attachShadow({mode: 'closed'});
      root.innerHTML = '<style>:host { --ink: #00ff00 }</style><slot></slot>';
    });
    await color('rgb(0, 128, 128)');
    assert.equal((await facts()).indexedScopes, false);
    await page.evaluate(() => document.querySelector('#plugin').replaceWith(document.querySelector('#swatch')));
    await color('rgb(128, 0, 128)');
    rows.push({name: 'closed-shadow-host-color-inheritance-and-removal'});
  } finally {
    await page.close();
  }
}

// Source owns the class list, alignment, and CSS. Supply the DOM attributes
// from each React portal separately so a new Source case cannot pass silently.
const owners = {
  Menu: 'menu-trigger', TaskMenu: 'task-menu', PickerPopover: 'schedule-date',
  ScheduleCatalogAction: 'schedule-catalog', SubagentHeaderLineage: 'subagents',
  ApprovalPanel: 'approval-warning', JobListAction: 'jobs', ContextMeter: 'context',
  'stat-dialog': 'stat', FontNotice: 'font-notice', PluginManagerPage: 'registry', inspector: 'type-filter',
};

async function panelFixtures(source) {
  const test = await readFile(join(source, 'apps/web/tests/anchored-panels.e2e.ts'), 'utf8');
  const inventory = test.match(/const PANELS = \[([\s\S]*?)\] as const/);
  assert.ok(inventory, 'Review the upstream panel inventory');
  const fixtures = [];
  for (const line of inventory[1].trim().split(/\r?\n/)) {
    const entry = line.trim().match(/^\{ file: '([^']+)', classes: '([^']+)', align: '(start|end)' \},?$/);
    assert.ok(entry, 'Review upstream panel entry ' + line);
    const [, file, classes, align] = entry;
    const owner = file.split('/').at(-1).replace('.module.css', '');
    const name = owners[owner];
    assert.ok(name, 'Review upstream portal attributes for ' + file);
    const css = await readFile(join(source, 'packages', file), 'utf8');
    fixtures.push({name, classes, align, css});
    if (owner === 'PickerPopover') fixtures.push({name: 'schedule-clock', classes, align, css});
  }
  const pairs = fixtures.map(item => item.name + '-' + item.align);
  assert.equal(new Set(pairs).size, pairs.length, 'Duplicate panel and alignment in upstream inventory');
  const expected = Object.values(owners).flatMap(name => {
    if (['menu-trigger', 'task-menu'].includes(name)) return [name + '-start', name + '-end'];
    return [name + (['approval-warning', 'registry'].includes(name) ? '-end' : '-start')];
  });
  assert.deepEqual(new Set(pairs), new Set([...expected, 'schedule-clock-start']));
  return fixtures;
}

async function measurePanel(browser, script, {name, classes, align, css}, legacy) {
  const page = await browser.newPage({viewport: {width: 1400, height: 600}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    await page.setContent(`<!doctype html><style>${css}
      #panel {display:flex;flex-direction:column}
      #scroller {overflow:auto;min-height:0}
      #content {width:180px;flex:none}
      #trigger {position:absolute;width:100px;height:28px}
    </style><button id="trigger">Trigger</button>`);
    await page.addScriptTag({content: script});
    const above = ['stat', 'context', 'approval-warning'].includes(name);
    const observations = {};
    const scenarios = [
      ['normal', 700, 286, 60], ['tall', 700, 286, 2000],
      ['flip', 700, above ? 24 : 548, 60], ['edge', align === 'end' ? 16 : 1270, 286, 60],
      ['narrow', 145, 286, 2000],
    ];
    if (legacy) scenarios.push(['desktop', 145, 286, 2000]);
    for (const [scenario, x, y, height] of scenarios) {
      if (scenario === 'narrow') await page.setViewportSize({width: 390, height: 600});
      const inset = scenario === 'desktop' ? 60 : 12;
      const label = name + '-' + align + '/' + scenario;
      const box = await page.evaluate(async ({name, classes, align, x, y, height, inset}) => {
        const trigger = document.querySelector('#trigger');
        trigger.style.anchorName = '--dsh-' + name + '-r1';
        trigger.style.top = y + 'px';
        trigger.style.left = x + 'px';
        // Remount to reset the native engine's last successful position-try.
        document.querySelector('#panel')?.remove();
        const panel = document.createElement(({registry: 'fieldset', 'schedule-catalog': 'ul'})[name] || 'div');
        panel.className = classes;
        panel.id = 'panel';
        panel.style.positionAnchor = trigger.style.anchorName;
        if (inset === 60) panel.style.setProperty('--dsh-frame-overlay-top', 'calc(40px + 20px)');
        if (['menu-trigger', 'task-menu'].includes(name)) panel.setAttribute('role', 'menu');
        else if (!['registry', 'schedule-catalog', 'jobs'].includes(name)) panel.setAttribute('role', 'dialog');
        if (['menu-trigger', 'subagents', 'jobs', 'approval-warning', 'type-filter'].includes(name)) {
          panel.dataset.menuMaterial = 'translucent';
          panel.style.setProperty('--dsh-menu-anchor', '--dsh-menu-r2');
        }
        if (name === 'menu-trigger') {
          panel.dataset.anchorSide = 'bottom';
          panel.dataset.anchorAlign = align;
        }
        if (name === 'subagents') panel.dataset.subagentPanel = 'true';
        if (name === 'registry') panel.dataset.installRegistry = '';
        panel.innerHTML = '<div id="scroller"><div id="content">Content</div></div>';
        panel.querySelector('#content').style.height = height + 'px';
        document.body.append(panel);
        for (let frame = 0; frame < 4; frame++) await new Promise(requestAnimationFrame);
        const rect = panel.getBoundingClientRect(), scroller = panel.firstChild;
        scroller.scrollTop = 100;
        const state = window.__dshAnchorCompatibility;
        return {x: rect.left, y: rect.top, width: rect.width, height: rect.height,
          scroll: scroller.scrollTop, local: panel.dataset.dshMenuPosition,
          checks: state?.checks, observers: state?.observers, error: state?.error};
      }, {name, classes, align, x, y, height, inset});
      const viewport = page.viewportSize();
      assert.ok(box.width > 0 && box.height > 0 && box.x >= 11.9 && box.y >= inset - 0.1 &&
        box.x + box.width <= viewport.width - 11.9 && box.y + box.height <= viewport.height - 11.9,
      label + ' outside safe bounds ' + JSON.stringify(box));
      if (height === 2000) assert.ok(box.scroll > 0, label + ' must keep long content reachable');
      if (legacy) assert.ok(box.local && !box.checks && !box.observers && !box.error, label + ' used vendor');
      else assert.equal(box.local, undefined, label + ' must use native placement');
      if (scenario === 'normal' || scenario === 'tall') {
        const dx = align === 'end' ? box.x + box.width - (x + 100) : box.x - x;
        assert.ok(Math.abs(dx) < 1, label + ' lost the trigger edge');
      }
      if (scenario === 'flip') assert.ok(above ? box.y >= 52 : box.y + box.height <= 548, label + ' failed to flip');
      observations[scenario] = box;
    }
    assert.deepEqual(errors, []);
    return observations;
  } finally {
    await page.close();
  }
}

export async function checkPinnedPanels(source, browser, modern, script, rows) {
  for (const fixture of await panelFixtures(source)) {
    const name = 'pinned-' + fixture.name + '-' + fixture.align;
    const legacy = await measurePanel(browser, script, fixture, true);
    const native = modern ? await measurePanel(modern, script, fixture, false) : null;
    rows.push({name, legacy, native});
    for (const [scenario, box] of Object.entries(native || {})) {
      for (const key of ['x', 'y', 'width', 'height']) {
        const actual = legacy[scenario][key];
        assert.ok(Math.abs(actual - box[key]) < 1, `${name}/${scenario} ${key}: ${actual} vs ${box[key]}`);
      }
    }
  }
}
