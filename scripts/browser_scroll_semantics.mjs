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
        .a_content > :not([hidden]):not(:empty) ~ :not([hidden]):not(:empty){margin-top:var(--dsh-chat-flow-gap,4px)}
        .tint{color:color-mix(in srgb,red,blue)}
      </style>
      <style data-plugin="@deepseek-ai/dsh-client-ui-user-questions">.b_details > div + div{margin-top:12px}</style>
      <style data-plugin="@deepseek-ai/dsh-client-ui-workspace">
        .x_flatList > * + *, .x_searchTree > [role=treeitem] + [role=treeitem], .x_groupSection > * + *{margin-top:2px}
      </style>
      <style id="foreign">.plugin_details > div + div{margin-top:12px}</style>
      <div data-slot="conversation.chat.flow" id="flow"><div hidden>hidden</div><div class="a_flowItem"><div data-slot="conversation.chat.node"></div></div><div data-chat-flow-key="1" data-chat-group-part="response">answer</div><div id="message">plugin</div><div class="a_running">running</div></div>
      <div class="a_content" id="group"><div data-chat-flow-key="2">a</div><span></span><div>b</div></div>
      <div class="b_details"><div>a</div><span>b</span><div>c</div><div data-chat-flow-key="3">d</div></div>
      <div class="x_flatList"><p style="margin:0">first</p>text<span>second</span></div>`);
    const read = () => page.evaluate(() => Array.from(document.querySelectorAll(
      '#flow > *, #group > *, .b_details > div, .x_flatList > *'), el => getComputedStyle(el).marginTop));
    const before = await read();
    await page.addScriptTag({content: script});
    await page.waitForFunction(() => document.querySelector('style[data-dsh-color-mix-fallback]') &&
      document.querySelector('#message').hasAttribute('data-dsh-host-gap-peer'));
    assert.deepEqual(await read(), before);
    assert.equal(await page.locator('#foreign').evaluate(el => el.sheet.cssRules[0].selectorText),
      '.plugin_details > div + div');
    assert.deepEqual(await page.evaluate(async () => {
      const msg = document.querySelector('#message'), group = document.querySelector('#group');
      const flow = document.querySelector('#flow'), parent = document.createElement('div');
      document.body.append(parent);
      const state = async () => {
        await Promise.resolve();
        return [msg.hasAttribute('data-dsh-host-gap-peer'), getComputedStyle(msg).marginTop];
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
    }), [[[true, '12px'], [false, '12px'], [true, '4px'], [false, '0px'], [true, '4px']], false, 0]);
    rows.push({name:'scroll-gaps-preserve-mixed-children-and-release'});

    await page.evaluate(() => {
      document.body.innerHTML = `<style>
        [data-conversation-scroll]{width:400px;height:300px;overflow:auto}
        #portal{position:fixed;top:350px;width:300px;left:20px}
        [data-changes-hover-preview],[data-review-view]{height:120px;overflow:auto}
        #dock{visibility:hidden;transition:visibility 0s linear 120ms}
        [data-sidebar-right-open] #dock{visibility:visible;transition:none}
        [data-sidebar-right-panel]{position:absolute;left:470px;top:0;width:240px}
        .tall{height:2000px}
      </style>
      <div data-conversation-scroll><div data-changed-files><button>Changes</button></div><div class="tall"></div></div>
      <div id="portal"><div data-changes-hover-preview><div class="tall"></div></div></div>
      <div data-sidebar-right-panel="push" data-sidebar-right-open>
        <div id="dock" data-dockkit-host="dock"><div data-changes-review><div data-review-view><div class="tall"></div></div></div></div>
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
    assert.equal(await toggle(false), 120);
    await page.waitForFunction(() => document.querySelector('#dock [data-review-view]').clientHeight === 0);
    assert.equal(await page.locator('[data-dockkit-host="float"] [data-review-view]').evaluate(el => el.clientHeight), 120);
    assert.equal(await toggle(true), 120);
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
    assert.equal(await page.locator('#dock [data-review-view]').evaluate(el => el.scrollTop), 216);
    assert.deepEqual(errors, []);
    rows.push({name:'scroll-review-wheel-boundary-and-dock-restoration'});
  } finally {
    await page.close();
  }
}
