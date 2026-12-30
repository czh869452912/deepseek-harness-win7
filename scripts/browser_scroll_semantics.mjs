/** Behavior of the pinned chat and review surfaces under the Blink 108 adapter. */
import assert from 'node:assert/strict';

export async function checkScrollSurfaces(browser, script, rows) {
  const page = await browser.newPage({viewport: {width: 960, height: 660}});
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    await page.setContent(`<!doctype html>
      <style data-plugin="@deepseek-ai/dsh-client-ui-chat">
        :is(.a_column,[data-slot="conversation.chat.flow"]) > :not([hidden]):not(.a_textInteraction):not(.a_flowItem:is(:empty,:has(> [data-slot="conversation.chat.node"]:empty)))
          ~ :not([hidden]):not(.a_textInteraction):not(.a_flowItem:is(:empty,:has(> [data-slot="conversation.chat.node"]:empty))) {
            margin-top:var(--dsh-chat-flow-gap,4px)
        }
        :is(.a_column,[data-slot="conversation.chat.flow"]) > [data-chat-group-part="response"]:not([hidden]):not(:empty)
          + :not([hidden]):not(.a_running){--dsh-chat-flow-gap:12px}
        :is(.a_column,[data-slot="conversation.chat.flow"]) > [data-chat-flow-kind="turn-process"]:not(:empty,:has(> [data-slot="conversation.chat.node"]:empty)) + :not([hidden]),
        :is(.a_column,[data-slot="conversation.chat.flow"]) > [data-chat-flow-kind="turn-process"] + :not([hidden]):not([data-pending-steering]){--dsh-chat-flow-gap:16px}
        .a_flowItem[data-chat-flow-kind="turn-tail"] + .a_running {display:none}
        :where(.a_column > [data-slot="conversation.chat.flow"] > .a_flowItem[data-chat-flow-kind="steering"]) + .a_running {animation-name:entering}
        .a_running + [data-pending-steering]{--dsh-chat-flow-gap:0px}
        .a_content > :not([hidden]):not(:empty) ~ :not([hidden]):not(:empty){margin-top:var(--dsh-chat-flow-gap,4px)}
        .tint{color:color-mix(in srgb,red,blue)}
      </style>
      <style data-plugin="@deepseek-ai/dsh-client-ui-user-questions">.b_details > div + div{margin-top:12px}</style>
      <style data-plugin="@deepseek-ai/dsh-client-ui-workspace">
        .x_flatList > * + *, .x_searchTree > [role=treeitem] + [role=treeitem], .x_groupSection > * + *{margin-top:2px}
      </style>
      <style id="foreign">.plugin_details > div + div{margin-top:12px}</style>
      <style id="widths" data-plugin="@deepseek-ai/dsh-client-ui-conversation">
        .c_body{
          --dsh-chat-content-width:var(--dsh-chat-user-width,clamp(680px, calc(var(--dsh-conversation-column-width,0px) * .64), 920px));
          --dsh-composer-card-max-width:calc(var(--dsh-chat-content-width) + 32px)
        }
      </style>
      <div id="column" data-phase="active" style="--dsh-conversation-column-width:800px">
        <div class="c_body" data-conversation-content data-conversation-region="chat">
          <div style="width:var(--dsh-chat-content-width)"></div><div style="width:var(--dsh-composer-card-max-width)"></div>
        </div>
        <div style="width:var(--dsh-conversation-column-width)"></div>
      </div>
      <div data-slot="conversation.chat.flow" id="flow"><div hidden>hidden</div><div class="a_flowItem"><div data-slot="conversation.chat.node"></div></div><div data-chat-flow-key="1" data-chat-group-part="response">answer</div><div id="message">plugin</div><div class="a_running">running</div></div>
      <div class="a_content" id="group"><div data-chat-flow-key="2">a</div><span></span><div>b</div></div>
      <div class="b_details"><div>a</div><span>b</span><div>c</div><div data-chat-flow-key="3">d</div></div>
      <div class="x_flatList"><p style="margin:0">first</p>text<span>second</span></div>`);
    const read = () => page.evaluate(() => Array.from(document.querySelectorAll(
      '#flow > *, #group > *, .b_details > div, .x_flatList > *'), el => getComputedStyle(el).marginTop));
    const before = await read();
    // Measure the same sequence with native selectors first. Include an empty
    // slot, searchable hidden rows, unkeyed plugins and a moving process header.
    const sequence = () => page.evaluate(async () => {
      const parent = document.createElement('div');
      parent.setAttribute('data-slot','conversation.chat.flow');
      parent.innerHTML = '<div class="a_flowItem"><div data-slot="conversation.chat.node"></div></div>' +
        '<div data-chat-group-part="response">text</div><div>unkeyed</div>' +
        '<div class="a_flowItem" data-chat-flow-kind="turn-process"><div data-slot="conversation.chat.node"></div></div>' +
        '<div data-pending-steering>waiting</div>';
      document.body.append(parent);
      const [first, answer, unkeyed, header, pending] = parent.children;
      const result = [];
      async function record() {
        await Promise.resolve();
        result.push(Array.from(parent.children, el => getComputedStyle(el).marginTop));
      }
      await record();
      first.firstChild.textContent = 'first';
      await record();
      first.setAttribute('hidden', 'until-found');
      answer.setAttribute('hidden', '');
      await record();
      answer.removeAttribute('hidden');
      answer.textContent = '';
      await record();
      answer.textContent = 'back';
      header.firstChild.textContent = 'process';
      await record();
      header.firstChild.replaceChildren();
      pending.removeAttribute('data-pending-steering');
      await record();
      parent.insertBefore(header, unkeyed);
      await record();
      header.remove();
      await record();
      answer.removeAttribute('data-chat-group-part');
      await record();
      parent.remove();
      return result;
    });
    const native = await sequence();
    const running = () => page.evaluate(async () => {
      const column = document.createElement('div');
      column.className = 'a_column';
      column.innerHTML = '<div data-slot="conversation.chat.flow"><div class="a_flowItem" data-chat-flow-kind="turn-tail">end</div>' +
        '<div class="a_running">working</div><div data-pending-steering>queued</div></div>';
      document.body.append(column);
      const flow = column.firstChild;
      const [tail, status, pending] = flow.children;
      const state = async () => {
        await Promise.resolve();
        const style = getComputedStyle(status);
        return [style.display, style.animationName, getComputedStyle(pending).marginTop];
      };
      const results = [await state()];
      tail.setAttribute('data-chat-flow-kind', 'steering');
      results.push(await state());
      column.classList.remove('a_column');
      results.push(await state());
      column.classList.add('a_column');
      flow.insertBefore(document.createTextNode('between'), status);
      results.push(await state());
      flow.insertBefore(pending, status);
      results.push(await state());
      flow.append(pending);
      status.removeAttribute('class');
      results.push(await state());
      status.className = 'a_running';
      results.push(await state());
      column.remove();
      return results;
    });
    const nativeRunning = await running();
    const widths = () => page.evaluate(async () => {
      const column = document.getElementById('column'), chat = column.firstElementChild;
      const dimensions = [];
      for (const preference of [null, '748px', '810px', null]) {
        column.style.setProperty('--dsh-chat-user-width', preference);
        for (const width of [424, 1062, 1063, 1200, 1437, 1438, 1700, 800]) {
          column.style.setProperty('--dsh-conversation-column-width', width + 'px');
          await Promise.resolve();
          dimensions.push([...chat.children, chat.nextElementSibling].map(el => el.getBoundingClientRect().width));
        }
      }
      return dimensions;
    });
    const nativeWidths = await widths();
    await page.addScriptTag({content: script});
    await page.waitForFunction(() => document.querySelector('style[data-dsh-color-mix-fallback]') &&
      document.querySelector('#message').hasAttribute('data-dsh-host-gap-peer'));
    assert.deepEqual(await read(), before);
    assert.deepEqual(await sequence(), native);
    assert.deepEqual(await running(), nativeRunning);
    const column = page.locator('#column');
    const bound = () => column.getAttribute('data-dsh-host-column-bound');
    assert.equal(await bound(), 'min');
    assert.deepEqual(await widths(), nativeWidths);
    assert.deepEqual(await column.evaluate(el => {
      const state = () => el.getAttribute('data-dsh-host-column-bound');
      window.dispatchEvent(new PageTransitionEvent('pagehide', {persisted:true}));
      const hidden = state();
      window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}));
      return [hidden, state()];
    }), [null, 'min']);
    assert.deepEqual(await column.evaluate(async root => {
      const values = [];
      for (const value of ['1700px', '1450px', '1200px', '900px', 'calc(1px + 1500px)', '']) {
        root.style.setProperty('--dsh-conversation-column-width', value);
        await Promise.resolve();
        values.push(root.getAttribute('data-dsh-host-column-bound'));
      }
      root.style.setProperty('--dsh-conversation-column-width', '900px');
      return values;
    }), ['max','max',null,'min',null,null]);
    assert.equal(await bound(), 'min');
    await page.locator('#widths').evaluate(el => {el.textContent = el.textContent.replace('680px', '630px');});
    assert.equal(await bound(), null);
    assert.equal(await column.locator('.c_body > div').first().evaluate(el => el.offsetWidth), 630);
    rows.push({name:'scroll-stable-column-bounds-and-user-width'});
    const remaining = await page.locator('style[data-plugin="@deepseek-ai/dsh-client-ui-chat"]').evaluate(el =>
      Array.from(el.sheet.cssRules, rule => rule.selectorText).filter(s => s?.includes(' + ') || s?.includes(' ~ ')));
    assert.deepEqual(remaining, [], 'No list-wide sibling invalidation when the status is present');
    assert.equal(await page.locator('#foreign').evaluate(el => el.sheet.cssRules[0].selectorText),
      '.plugin_details > div + div');
    assert.deepEqual(await page.evaluate(async () => {
      const msg = document.querySelector('#message'), group = document.querySelector('#group');
      const flow = document.querySelector('#flow'), parent = document.createElement('div');
      document.body.append(parent);
      const state = async () => {
        await Promise.resolve();
        return getComputedStyle(msg).marginTop;
      };
      const values = [await state()];
      msg.setAttribute('data-chat-flow-key', 'new');
      values.push(await state());
      group.append(msg);
      msg.removeAttribute('data-chat-flow-key');
      values.push(await state());
      group.removeAttribute('class');
      values.push(await state());
      group.className = 'a_content';
      values.push(await state());
      parent.append(group.cloneNode(true));
      group.remove();
      await Promise.resolve();
      const removed = msg.hasAttribute('data-dsh-host-gap-peer');
      flow.removeAttribute('data-slot');
      document.querySelectorAll('style[data-plugin]').forEach(s => s.remove());
      await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
      return [values, removed, document.querySelectorAll('[data-dsh-host-gap-peer]').length];
    }), [['12px', '12px', '4px', '0px', '4px'], false, 0]);
    rows.push({name:'scroll-gaps-preserve-mixed-children-and-release'});

    // A small scroll stays inside one file button. Its hover must be able
    // to resume, but not after a click or a move away from the button.
    await page.evaluate(() => {
      document.body.innerHTML = `<div data-conversation-scroll style="height:260px;overflow:auto">
        <div data-changed-files data-single><span id="anchor"><button style="height:180px">file</button></span></div>
        <div style="height:800px"></div></div>`;
      const anchor = document.querySelector('#anchor');
      window.dwellEvents = [];
      for (const type of ['pointerover','pointerout','click']) anchor.addEventListener(type, e => {
        if (type === 'click' || !e.isTrusted) dwellEvents.push(type);
      });
    });
    await page.locator('#anchor button').hover();
    await page.mouse.wheel(0, 8);
    await page.waitForFunction(() => window.dwellEvents.includes('pointerover'));
    await page.mouse.wheel(0, 8);
    await page.waitForFunction(() => window.dwellEvents.length === 3);
    await page.mouse.down();
    await page.mouse.up();
    await page.waitForTimeout(400);
    assert.deepEqual(await page.evaluate(() => window.dwellEvents), ['pointerout','pointerover','pointerout','click']);
    await page.mouse.wheel(0, 8);
    await page.waitForFunction(() => window.dwellEvents.length === 5);
    await page.mouse.move(450, 280);
    await page.waitForTimeout(400);
    assert.equal(await page.evaluate(() => window.dwellEvents.length), 5);
    rows.push({name:'scroll-pending-preview-restart-and-cancel'});

    // The widest line is neither at the top nor at the end. A permanent
    // placeholder for it would silently shorten the horizontal scroll range.
    await page.evaluate(() => {
      const portal = document.createElement('span');
      portal.id = 'diffPortal';
      portal.innerHTML = `<div id="diffCard" style="position:fixed;top:8px;left:8px">
        <div data-changes-hover-preview><p role="status">Loading</p></div></div>`;
      document.body.append(portal);
    });
    await page.waitForFunction(() => document.querySelector('#diffCard').style.clipPath);
    const initial = await page.evaluate(async () => {
      const view = document.createElement('div');
      view.setAttribute('data-review-view', 'unified');
      view.style.cssText = 'display:grid;grid-template-columns:minmax(max-content,100%);width:260px;height:220px;overflow:auto';
      const hunk = view.appendChild(document.createElement('section'));
      for (let i=0; i<640; i++) {
        const line = hunk.appendChild(document.createElement('div'));
        line.setAttribute('data-diff-line', 'add');
        line.style.cssText = 'font:14px/22px monospace;white-space:pre;min-height:22px';
        line.textContent = i === 385 ? 'width-test'.repeat(21) : 'line-' + i;
      }
      const reference = view.cloneNode(true);
      reference.id = 'fullDiff';
      document.body.append(reference);
      document.querySelector('#diffCard p').replaceWith(view);
      document.querySelector('#diffCard').setAttribute('data-closing', '');
      await Promise.resolve();
      return [getComputedStyle(hunk.children[385]).contentVisibility, view.scrollHeight, reference.scrollHeight];
    });
    assert.deepEqual(initial, ['auto', 640*22, 640*22]);
    await page.waitForTimeout(180);
    assert.equal(await page.locator('#diffCard [data-dsh-host-measured]').count(), 0);
    await page.locator('#diffCard').evaluate(card => card.removeAttribute('data-closing'));
    await page.waitForFunction(() =>
      getComputedStyle(document.querySelector('#diffCard section').children[385]).contentVisibility === 'visible');
    const ranges = await page.evaluate(() => {
      const ref = document.querySelector('#fullDiff'), view = document.querySelector('#diffCard [data-review-view]');
      const range = new Range();
      range.selectNodeContents(view);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      const copied = getSelection().toString();
      getSelection().removeAllRanges();
      return [view.scrollWidth === ref.scrollWidth, view.scrollWidth > 1000,
        copied.includes('width-test'.repeat(21)), copied.includes('line-639'), document.querySelector('#diffCard').style.clipPath];
    });
    assert.deepEqual(ranges, [true,true,true,true,'']);
    assert.deepEqual(await page.evaluate(() => {
      const hunk = document.querySelector('#diffCard section');
      const view = hunk.parentElement;
      const style = () => getComputedStyle(hunk.children[105]).contentVisibility;
      view.setAttribute('data-review-wrap', '');
      const wrap = style();
      view.removeAttribute('data-review-wrap');
      view.setAttribute('data-review-view', 'split');
      const split = style();
      window.dispatchEvent(new PageTransitionEvent('pagehide', {persisted:true}));
      const released = !hunk.querySelector('[data-dsh-host-measured]');
      document.querySelector('#diffPortal').remove();
      document.querySelector('#fullDiff').remove();
      window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}));
      return [wrap, split, released];
    }), ['visible','visible',true]);
    rows.push({name:'scroll-large-hover-preserves-offscreen-width-and-selection'});

    await page.evaluate(() => {
      document.body.innerHTML = `<style>
        [data-conversation-scroll]{width:400px;height:300px;overflow:auto}
        #portal{position:fixed;top:350px;width:300px;left:20px}
        [data-changes-hover-preview],[data-review-view],[data-code-block-content]{height:120px;width:220px;overflow:auto}
        [data-code-block-content] pre{height:1600px;width:800px}
        #dock{visibility:hidden;transition:visibility 0s linear 120ms}
        [data-sidebar-right-open] #dock{visibility:visible;transition:none}
        [data-sidebar-right-panel]{position:absolute;left:470px;top:0;width:240px}
        .tall{height:2000px}
      </style>
      <div data-conversation-scroll><div data-changed-files><button>Changes</button></div><div class="tall"></div></div>
      <span><div id="portal"><div data-changes-hover-preview><div class="tall"></div></div></div></span>
      <div data-sidebar-right-panel="push" data-sidebar-right-open>
        <div id="dock" data-dockkit-host="dock">
          <div data-changes-review><div data-review-view><div class="tall"></div></div></div>
          <div data-textpreview-body><div data-code-preview><div data-code-block-content id="source"><pre>line 1</pre></div></div></div>
          <div data-textpreview-body><div data-code-block-content id="markdown">other renderer</div></div>
          <div data-sidebar-terminal><div data-code-block-content id="terminal">terminal</div></div>
        </div>
        <div data-dockkit-host="float"><div data-changes-review><div data-review-view>float</div></div></div>
      </div>`;
    });
    const hidden = () => document.querySelector('#portal').hasAttribute('data-dsh-host-paused-preview');
    await page.locator('[data-changed-files] button').hover();
    await page.mouse.wheel(0, -100);
    await page.waitForTimeout(60);
    assert.equal(await page.evaluate(hidden), false, 'No movement at the boundary');
    await page.mouse.wheel(0, 110);
    await page.waitForFunction(hidden);
    await page.mouse.move(420, 280);
    assert.equal(await page.evaluate(hidden), false);
    // Blink latches successive ticks of the same wheel gesture. Move onto
    // the newly visible preview and start a separate gesture there.
    await page.locator('[data-changes-hover-preview]').hover();
    await page.waitForTimeout(350);
    await page.mouse.wheel(0, 110);
    await page.waitForFunction(() => document.querySelector('[data-changes-hover-preview]').scrollTop > 0);
    assert.equal(await page.evaluate(hidden), false);
    const toggle = open => page.evaluate(open => {
      const panel = document.querySelector('[data-sidebar-right-panel]');
      if (open) panel.removeAttribute('aria-hidden');
      else panel.setAttribute('aria-hidden', 'true');
      panel.toggleAttribute('data-sidebar-right-open', open);
      return document.querySelector('#dock [data-review-view]').clientHeight;
    }, open);
    await page.locator('#dock [data-review-view]').evaluate(el => {el.scrollTop = 216;});
    await page.locator('#source').evaluate(el => {el.scrollTop = 376; el.scrollLeft = 77;});
    const sourceState = () => page.locator('#source').evaluate(el => [el.clientHeight, el.scrollTop, el.scrollLeft]);
    const sourcePosition = [120, 376, 77];
    assert.deepEqual(await sourceState(), sourcePosition);
    assert.equal(await toggle(false), 120);
    await page.waitForFunction(() => document.querySelector('#dock [data-review-view]').clientHeight === 0);
    assert.equal((await sourceState())[0], 0, 'Closed source previews should leave layout after the slide');
    assert.deepEqual(await page.locator('#terminal,#markdown').evaluateAll(els => els.map(el => el.clientHeight)), [120,120]);
    assert.equal(await page.locator('[data-dockkit-host="float"] [data-review-view]').evaluate(el => el.clientHeight), 120);
    assert.equal(await toggle(true), 120);
    assert.deepEqual(await sourceState(), sourcePosition);
    assert.equal(await page.locator('#dock [data-review-view]').evaluate(el => el.scrollTop), 216);
    await toggle(false);
    await toggle(true);
    await page.waitForTimeout(180);
    assert.equal(await page.locator('#dock [data-review-view]').evaluate(el => el.clientHeight), 120);
    await toggle(false);
    await page.waitForFunction(() => document.querySelector('#dock [data-review-view]').clientHeight === 0);
    assert.deepEqual(await page.evaluate(() => {
      const panel = document.querySelector('[data-sidebar-right-panel]');
      const marker = 'data-dsh-host-closed-dock';
      window.dispatchEvent(new PageTransitionEvent('pagehide', {persisted:true}));
      const released = !panel.hasAttribute(marker);
      window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}));
      return [released, panel.hasAttribute(marker)];
    }), [true, true]);
    assert.equal(await toggle(true), 120);
    assert.deepEqual(await sourceState(), sourcePosition);
    assert.equal(await page.locator('#dock [data-review-view]').evaluate(el => el.scrollTop), 216);
    assert.deepEqual(errors, []);
    rows.push({name:'scroll-review-wheel-boundary-and-dock-restoration'});
  } finally {
    await page.close();
  }
}
