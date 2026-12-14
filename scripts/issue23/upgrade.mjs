/** Replay the upstream switch from explicit reveal flags to sibling selectors. */
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {chromium} from '../../reference/node_modules/.pnpm/playwright@1.61.1/node_modules/playwright/index.mjs';
import {browserCompatibilityInput} from '../browser_compat_input.mjs';

const change = 'f808112ec8cf2849b196a6e38c501944a49a867f';
const file = 'packages/client/ui-chat/src/client/chat/MessageIconActions.module.css';
const git = (...args) => execFileSync('git', ['-C', 'reference', ...args], {encoding:'utf8'});
const input = await browserCompatibilityInput('dsh/host/browser_compat');
const executables = process.argv.slice(2);
assert.ok(executables.length, 'Pass one or more browser executable paths');
for (const executablePath of executables) {
  const browser = await chromium.launch({executablePath});
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.setContent('<style id="upstream"></style><main></main>');
    await page.addScriptTag({content:input.script});
    const legacy = await page.evaluate(() => !CSS.supports('anchor-name: --dsh-native'));
    async function state(opacity, markers) {
      await page.waitForFunction(([values, count]) =>
        [...document.querySelectorAll('.actions')].map(e=>getComputedStyle(e).opacity).join(',')===values &&
        document.querySelectorAll('[data-dsh-host-earlier-message]').length===count, [opacity, markers]);
    }
    for (const ref of [change+'^', change, 'HEAD']) {
      const commit = git('rev-parse', ref).trim();
      const css = git('show', commit+':'+file);
      const old = ref.endsWith('^');
      const count = !old && legacy ? 2 : 0;
      await page.mouse.move(600, 500);
      await page.evaluate(({css, old}) => {
        document.querySelector('main').innerHTML = ['user','steering','user'].map((kind,i)=>
          '<div data-chat-flow-kind="'+kind+'"'+(old && i<2?' data-actions-reveal="hover"':'')+
          '><button class="actions">'+i+'</button></div>').join('');
        document.querySelector('#upstream').textContent = css;
      }, {css, old});
      await state('0,0,1', count);
      await page.locator('.actions').first().hover();
      await state('1,0,1', count);
      await page.mouse.move(600, 500);
      await page.locator('.actions').nth(1).focus();
      await state('0,1,1', count);
      await page.evaluate(() => document.activeElement.blur());
      if (!old) {
        await page.evaluate(() => {
          const main = document.querySelector('main');
          main.append(main.firstElementChild);
        });
        await state('0,0,1', count);
      }
      console.log(JSON.stringify({commit, browser:browser.version(), markers:count, adapter:input.sha256,
        css:createHash('sha256').update(css).digest('hex')}));
    }
    await page.evaluate(() => document.querySelector('#upstream').remove());
    await state('1,1,1', 0);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}
