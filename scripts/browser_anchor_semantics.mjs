/** Real Chromium capability checks, independent of the application journey. */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {browserCompatibilityInput} from './browser_compat_input.mjs';
import {checkOverlayPalette,checkMixedPanels,checkPinnedPanels} from './browser_overlay_semantics.mjs';
import {checkScrollSurfaces} from './browser_scroll_semantics.mjs';
const [source,out,legacyExecutable,modernExecutable]=process.argv.slice(2),root=process.cwd();
assert.ok(source&&out,'Explicit Source and fresh output directory required');
await fs.mkdir(out,{recursive:false});
const {chromium}=await import(pathToFileURL(path.join(source,'node_modules/.pnpm/playwright@1.61.1/node_modules/playwright/index.mjs')));
const input=await browserCompatibilityInput(path.join(root,'dsh/host/browser_compat'));
const result={fallback:'Browser plugin not available',inputSha256:input.sha256,errors:[],rows:[],passed:false};
const browser=await chromium.launch({executablePath:legacyExecutable??path.join(root,'.goose/tools/chromium-1058931/chrome-win/chrome.exe'),headless:true});
try{
  const page=await browser.newPage({viewport:{width:900,height:600}});page.setDefaultTimeout(10000);
  page.on('pageerror',error=>result.errors.push(error.message));
  page.on('console',message=>{if(['error','warning'].includes(message.type()))result.errors.push(message.text())});
  const css=`#trigger{position:absolute;left:600px;top:80px;width:40px;height:30px}
    .target{position:fixed;top:max(12px,calc(anchor(bottom) + 4px));bottom:12px;
      left:12px;right:max(12px,anchor(right));width:144px;height:76px;
      margin:0;justify-self:end;align-self:start;
      --paint:color-mix(in srgb,#ff0000 50%,#0000ff);background:var(--paint)}`;
  await page.setContent(`<style id="original">${css}</style><button id="trigger">More</button>`);
  await page.addScriptTag({content:input.script});
  assert.deepEqual(await page.evaluate(()=>{
    const backing=document.createElement('div');
    backing.className='rebuilt-backing';
    backing.setAttribute('data-menu-backing','');
    backing.setAttribute('aria-hidden','true');
    backing.style.cssText='--dsh-menu-anchor:--dsh-menu-test;--dsh-menu-enter:40ms;--dsh-menu-dismiss:80ms';
    const marker=document.createElement('div');
    document.body.append(backing,marker);
    const returned=document.body.appendChild(backing)===backing;
    const webSkipped=document.body.lastElementChild===marker;
    document.documentElement.dataset.platform='darwin';
    document.body.appendChild(backing);
    const darwinMoved=document.body.lastElementChild===backing;
    delete document.documentElement.dataset.platform;
    marker.setAttribute('data-menu-backing','');
    document.body.appendChild(marker);
    const unknownMoved=document.body.lastElementChild===marker;
    backing.remove();marker.remove();
    const newNodeInserted=document.body.appendChild(backing)===backing && backing.parentNode===document.body;
    backing.remove();
    return {returned,webSkipped,darwinMoved,unknownMoved,newNodeInserted};
  }),{returned:true,webSkipped:true,darwinMoved:true,unknownMoved:true,newNodeInserted:true});
  result.rows.push({name:'skip-shared-non-darwin-menu-backing-reinsert'});
  await page.evaluate(()=>document.documentElement.style.setProperty('--anchor-user','preserved','important'));
  result.version=browser.version();
  await checkOverlayPalette(browser,input.script,result.rows);
  await checkMixedPanels(browser,input.script,result.rows);
  await checkScrollSurfaces(browser,input.script,result.rows);
  await page.evaluate(()=>{
    const style=document.querySelector('button').style;
    style.setProperty('anchor-name','--first','important');
    if(style.anchorName!=='--first'||style.getPropertyPriority('anchor-name')!=='important')throw Error('CSSOM bridge');
    style.anchorName='--trigger';
  });
  async function open(){await page.evaluate(()=>{
    const node=document.createElement('div');node.id='target';node.className='target';node.textContent='Run now';
    node.style.positionAnchor='--trigger';document.body.append(node);
  });}
  async function positioned(){await page.waitForFunction(()=>{
    const a=document.querySelector('button').getBoundingClientRect(),node=document.querySelector('.target');
    if(!node)return false;const m=node.getBoundingClientRect();
    return Math.abs(m.right-a.right)<1&&Math.abs(m.top-a.bottom-4)<1&&window.__dshAnchorCompatibility.error===null;
  });}
  async function capture(name){const row=await page.evaluate(()=>({state:{...window.__dshAnchorCompatibility},
    menu:document.querySelector('.target')?.getBoundingClientRect().toJSON(),
    generated:document.querySelectorAll('[data-generated-by-polyfill]').length,
    rootVariables:Array.from(document.documentElement.style).filter(key=>key.startsWith('--anchor-')).length}));
    result.rows.push({name,...row});return row;}
  await open();await positioned();const initial=await capture('first-open');
  assert.ok(initial.state.observers>0&&initial.state.targets===1);
  assert.equal(initial.rootVariables,1,'Positioning must not add measured offsets to the document root');
  await page.waitForTimeout(500);await positioned();
  assert.equal((await capture('stable')).state.refreshes,initial.state.refreshes,'No feedback refresh loop');
  assert.equal(await page.locator('#original').textContent(),css,'Original stylesheet retained byte-for-byte');
  assert.equal(await page.locator('.target').evaluate(node=>getComputedStyle(node).backgroundColor),'rgb(128, 0, 128)');
  const beforeText=await capture('before-text');
  await page.evaluate(async()=>{
    document.querySelector('.target').firstChild.data='Run this task now';
    await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
  });
  await positioned();
  assert.equal((await capture('text-update')).state.checks,beforeText.state.checks);
  await page.evaluate(()=>document.querySelector('button').style.left='400px');await positioned();await capture('anchor-moved');
  await page.evaluate(()=>{
    const text=document.querySelector('#original').firstChild;
    text.data=text.data.replace('width:144px','width:180px');
  });
  await page.waitForFunction(()=>document.querySelector('.target').getBoundingClientRect().width===180);await positioned();
  const edited=await capture('stylesheet-replaced');
  assert.ok(edited.state.parseMisses>beforeText.state.parseMisses,'Changed CSS has to be parsed');
  for(let index=0;index<12;index++){
    await page.locator('.target').evaluate(node=>node.remove());
    await page.waitForFunction(()=>window.__dshAnchorCompatibility.observers===0&&!window.__dshAnchorCompatibility.active);
    await open();await positioned();
    const row=await capture('reopen-'+index);assert.equal(row.state.observers,initial.state.observers);
    if(index===0)assert.ok(row.state.parseHits>edited.state.parseHits,'Reopened menu reuses stylesheet parses');
    assert.equal(row.generated,initial.generated);assert.equal(row.rootVariables,initial.rootVariables);
  }
  await page.screenshot({path:path.join(out,'anchor-and-color-mix.png')});
  await page.locator('.target').evaluate(node=>node.remove());
  await page.waitForFunction(()=>window.__dshAnchorCompatibility.observers===0&&!window.__dshAnchorCompatibility.active);
  const removed=await capture('removed');assert.equal(removed.generated,0);assert.equal(removed.rootVariables,1);
  await page.evaluate(async()=>{
    document.body.append(document.createElement('section'));
    await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
  });
  const idle=await capture('idle-dom-change');
  assert.equal(idle.state.checks,removed.state.checks);
  assert.ok(idle.state.idleChecksSkipped>removed.state.idleChecksSkipped);
  // Observe the most recent plugin/style state as soon as a new menu mounts.
  await page.evaluate(()=>{
    const override=document.createElement('style');
    override.id='idle-override';
    override.textContent='.target{width:200px}';
    document.head.append(override);
  });
  await open();await positioned();
  await page.waitForFunction(()=>document.querySelector('.target').getBoundingClientRect().width===200);
  await page.evaluate(()=>{
    document.querySelector('.target').remove();
    document.querySelector('#idle-override').remove();
  });
  await page.waitForFunction(()=>!window.__dshAnchorCompatibility.active && !window.__dshAnchorCompatibility.observers);
  assert.equal(await page.evaluate(()=>document.documentElement.style.getPropertyValue('--anchor-user')),'preserved');
  assert.equal(await page.evaluate(()=>document.documentElement.style.getPropertyPriority('--anchor-user')),'important');
  await page.evaluate(()=>document.querySelector('button').style.removeProperty('anchor-name'));
  assert.equal(await page.locator('button').evaluate(node=>node.style.anchorName),'');
  assert.deepEqual(result.errors,[]);
  const external=await browser.newPage({viewport:{width:900,height:600}});
  await external.route('http://fixture.test/**',route=>{
    if (route.request().url().endsWith('/menu.css')) {
      return route.fulfill({contentType:'text/css',body:css+
        '#trigger{anchor-name:var(--dsh-model-anchor)}.target{position-anchor:var(--dsh-model-anchor)}'});
    }
    return route.fulfill({contentType:'text/html',body:
      '<link rel="stylesheet" href="/menu.css"><button id="trigger" style="--dsh-model-anchor:--picker">Model</button>'});
  });
  await external.goto('http://fixture.test/');
  await external.addScriptTag({content:input.script});
  await external.evaluate(()=>{
    const menu=document.createElement('div');
    menu.className='target';
    menu.role='menu';
    menu.style.setProperty('--dsh-model-anchor','--picker');
    document.body.append(menu);
  });
  await external.waitForFunction(()=>{
    const button=document.querySelector('#trigger'),menu=document.querySelector('.target');
    return Math.abs(menu.getBoundingClientRect().top-button.getBoundingClientRect().bottom-4)<1 &&
      getComputedStyle(menu).backgroundColor==='rgb(128, 0, 128)' && window.__dshAnchorCompatibility.targets===1;
  });
  result.rows.push({name:'external-model-stylesheet',state:await external.evaluate(()=>({...window.__dshAnchorCompatibility}))});
  const linkOverride=css.replace(' + 4px',' + 10px').replace('#ff0000','#00ff00')+
    '#trigger{anchor-name:var(--dsh-model-anchor)}.target{position-anchor:var(--dsh-model-anchor)}';
  await external.evaluate(text=>{
    document.querySelector('link').disabled=true;
    const replacement=document.createElement('style');
    replacement.id='replacement';
    replacement.textContent=text;
    document.head.append(replacement);
  },linkOverride);
  async function checkSheet(gap,backgroundColor) {
    await external.waitForFunction(({gap,backgroundColor})=>{
      const button=document.querySelector('#trigger'),menu=document.querySelector('.target');
      return Math.abs(menu.getBoundingClientRect().top-button.getBoundingClientRect().bottom-gap)<1 &&
        getComputedStyle(menu).backgroundColor===backgroundColor;
    },{gap,backgroundColor});
  }
  await checkSheet(10,'rgb(0, 128, 128)');
  result.rows.push({name:'inline-replacement',state:await external.evaluate(()=>({...window.__dshAnchorCompatibility}))});
  await external.evaluate(()=>{
    document.querySelector('#replacement').remove();
    document.querySelector('link').disabled=false;
  });
  await checkSheet(4,'rgb(128, 0, 128)');
  result.rows.push({name:'external-restored',state:await external.evaluate(()=>({...window.__dshAnchorCompatibility}))});
  await external.close();
  const backing=await browser.newPage();
  await backing.setContent(`<style>
    [data-menu-material]{anchor-name:var(--dsh-menu-anchor);position:absolute;top:60px;left:80px}
    [data-menu-backing]{display:none}
    html[data-platform="darwin"] [data-menu-backing]{display:block;position:fixed;
      position-anchor:var(--dsh-menu-anchor);top:anchor(top);left:anchor(left)}
  </style><div data-menu-material style="--dsh-menu-anchor:--menu">Visible menu</div>
    <div data-menu-backing style="--dsh-menu-anchor:--menu">Hidden backing</div>`);
  await backing.addScriptTag({content:input.script});
  await backing.waitForFunction(()=>window.__dshAnchorCompatibility.refreshes>0);
  assert.equal(await backing.evaluate(()=>window.__dshAnchorCompatibility.active),false);
  await backing.evaluate(()=>{document.documentElement.dataset.platform='darwin';});
  await backing.waitForFunction(()=>{
    const material=document.querySelector('[data-menu-material]').getBoundingClientRect();
    const background=document.querySelector('[data-menu-backing]').getBoundingClientRect();
    return window.__dshAnchorCompatibility.targets===1 &&
      Math.abs(material.top-background.top)<1 && Math.abs(material.left-background.left)<1;
  });
  await backing.evaluate(()=>{delete document.documentElement.dataset.platform;});
  await backing.waitForFunction(()=>!window.__dshAnchorCompatibility.active && !window.__dshAnchorCompatibility.targets);
  result.rows.push({name:'hidden-and-visible-menu-backing'});
  await backing.close();
  const sidebar = await browser.newPage({viewport:{width:800,height:600}});
  await sidebar.setContent('<style>#more{position:fixed;top:50px;left:20px;width:40px;height:30px}' +
    '.BB20QW_moreMenu,._portal_70kcw_43{position:fixed;box-sizing:border-box;width:288px;height:76px}' +
    '.other{position:fixed;top:anchor(bottom);left:anchor(left)}</style>' +
    '<button id="more" class="BB20QW_moreAnchor">More</button>');
  await sidebar.addScriptTag({content:input.script});
  await sidebar.evaluate(()=>{
    document.querySelector('#more').style.anchorName='--sidebar-test';
    const menu=document.createElement('div');
    menu.className='BB20QW_moreMenu';
    menu.setAttribute('role','menu');
    menu.dataset.menuMaterial='translucent';
    menu.style.setProperty('--dsh-menu-anchor','--dsh-menu-first');
    menu.dataset.anchorSide='bottom';
    menu.dataset.anchorAlign='start';
    menu.style.positionAnchor='--sidebar-test';
    document.body.append(menu);
  });
  async function checkSidebar(x,y) {
    await sidebar.waitForFunction(([x,y])=>{
      const {left,top}=document.querySelector('.BB20QW_moreMenu').getBoundingClientRect();
      const state=window.__dshAnchorCompatibility;
      return state.localTarget && state.targets===0 && state.checks===0 &&
        Math.abs(left-x)<1 && Math.abs(top-y)<1;
    },[x,y]);
  }
  await checkSidebar(20,84);
  const localQueries=await sidebar.evaluate(()=>window.__dshAnchorCompatibility.documentQueries);
  await sidebar.evaluate(()=>{
    const old=document.querySelector('#more');
    const replacement=old.cloneNode(true);
    replacement.style.left='48px';
    const container=document.createElement('div');
    container.append(replacement);
    old.replaceWith(container);
  });
  await checkSidebar(48,84);
  await sidebar.evaluate(()=>{
    const anchor=document.querySelector('#more');
    anchor.style.removeProperty('anchor-name');
    anchor.style.anchorName='--new-trigger';
    anchor.style.left='20px';
    document.querySelector('.BB20QW_moreMenu').style.positionAnchor='--new-trigger';
  });
  await checkSidebar(20,84);
  assert.equal(await sidebar.evaluate(()=>window.__dshAnchorCompatibility.documentQueries),localQueries);
  await sidebar.locator('.BB20QW_moreMenu').evaluate(menu=>{
    menu.style.setProperty('--dsh-frame-overlay-top','calc(40px + 60px)');
  });
  await sidebar.evaluate(()=>window.dispatchEvent(new Event('resize')));
  await checkSidebar(20,100);
  await sidebar.locator('.BB20QW_moreMenu').evaluate(menu=>{
    menu.style.removeProperty('--dsh-frame-overlay-top');
  });
  await sidebar.evaluate(()=>window.dispatchEvent(new Event('resize')));
  await checkSidebar(20,84);
  await sidebar.evaluate(()=>{
    const anchor=document.querySelector('#more');
    const scroller=document.createElement('div');
    scroller.style.cssText='position:fixed;inset:0 auto auto 0;width:100px;height:100px;overflow:auto';
    const content=document.createElement('div');
    content.style.cssText='position:relative;height:180px';
    document.body.append(scroller);
    scroller.append(content);
    content.append(anchor);
    anchor.style.position='absolute';
    scroller.scrollTop=25;
  });
  await checkSidebar(20,59);
  await sidebar.evaluate(()=>{
    const anchor=document.querySelector('#more');
    const scroller=anchor.parentElement.parentElement;
    document.body.append(anchor);
    anchor.style.position='fixed';
    scroller.remove();
  });
  await sidebar.locator('#more').evaluate(node=>{node.style.left='740px';node.style.top='545px';});
  await checkSidebar(500,465);
  await sidebar.setViewportSize({width:700,height:600});
  await checkSidebar(400,465);
  await sidebar.locator('.BB20QW_moreMenu').evaluate(node=>{node.style.height='120px';});
  await checkSidebar(400,421);
  await sidebar.evaluate(()=>{
    const anchor=document.createElement('button'), menu=document.createElement('div');
    anchor.style.cssText='position:fixed;left:330px;top:160px;width:60px;height:24px';
    anchor.style.anchorName='--second-menu';
    menu.className='_portal_70kcw_43';
    menu.setAttribute('role','menu');
    menu.dataset.menuMaterial='translucent';
    menu.style.setProperty('--dsh-menu-anchor','--dsh-menu-second');
    menu.dataset.anchorSide='top';
    menu.dataset.anchorAlign='end';
    menu.style.positionAnchor='--second-menu';
    document.body.append(anchor,menu);
  });
  await sidebar.waitForFunction(()=>{
    const menu=document.querySelector('._portal_70kcw_43'), rect=menu.getBoundingClientRect();
    return menu.hasAttribute('data-dsh-menu-position') && Math.abs(rect.left-102)<1 &&
      Math.abs(rect.top-80)<1 && window.__dshAnchorCompatibility.checks===0;
  });
  await checkSidebar(400,421);
  await sidebar.locator('._portal_70kcw_43').evaluate(node=>{node.dataset.anchorSide='right';});
  await sidebar.waitForFunction(()=>{
    const rect=document.querySelector('._portal_70kcw_43').getBoundingClientRect();
    return Math.abs(rect.left-394)<1 && Math.abs(rect.top-160)<1;
  });
  await sidebar.locator('._portal_70kcw_43').evaluate(node=>node.remove());
  await checkSidebar(400,421);
  await sidebar.evaluate(()=>{
    const other=document.createElement('div');
    other.className='other';
    other.style.positionAnchor='--new-trigger';
    document.body.append(other);
  });
  await sidebar.waitForFunction(()=>{
    const state=window.__dshAnchorCompatibility;
    const local=document.querySelector('.BB20QW_moreMenu');
    const rect=local.getBoundingClientRect();
    const other=document.querySelector('.other').getBoundingClientRect();
    return state.localTarget && state.active && state.targets===1 &&
      local.dataset.dshMenuPosition==='ordinary' && !local.hasAttribute('data-dsh-anchor-compat') &&
      Math.abs(rect.left-400)<1 && Math.abs(rect.top-421)<1 &&
      Math.abs(other.left-740)<1 && Math.abs(other.top-575)<1;
  },null,{timeout:3000});
  await sidebar.evaluate(()=>{
    document.querySelector('.other').remove();
  });
  await sidebar.waitForFunction(()=>{
    const state=window.__dshAnchorCompatibility;
    const rect=document.querySelector('.BB20QW_moreMenu').getBoundingClientRect();
    return state.localTarget && !state.active && !state.observers && !state.targets &&
      state.vendorExits===1 && state.documentQueries>state.checks &&
      Math.abs(rect.left-400)<1 && Math.abs(rect.top-421)<1;
  },null,{timeout:3000});
  await sidebar.evaluate(()=>{
    document.querySelector('.BB20QW_moreMenu').remove();
  });
  await sidebar.waitForFunction(()=>{
    const state=window.__dshAnchorCompatibility;
    return !state.localTarget && !state.active && !state.observers;
  });
  result.rows.push({name:'sidebar-local-menu-position-and-vendor-fallback'});
  await sidebar.close();
  const localPopups=await browser.newPage({viewport:{width:800,height:600}});
  await localPopups.setContent('<style>' +
    '.fixture{position:fixed;box-sizing:border-box;width:160px;height:76px}' +
    '#trigger,#model-trigger{position:fixed;left:650px;top:400px;width:42px;height:30px}' +
    '#parentAnchor{position:absolute;inset:0}</style>');
  await localPopups.addScriptTag({content:input.script});
  await localPopups.evaluate(()=>{
    const anchor=document.createElement('button');
    anchor.id='trigger';anchor.style.anchorName='--root';
    const parent=document.createElement('div');
    parent.className='fixture rebuilt-parent';
    parent.dataset.menuMaterial='translucent';
    parent.style.setProperty('--dsh-menu-anchor','--dsh-menu-parent');
    parent.dataset.anchorSide='bottom';
    parent.dataset.anchorAlign='end';
    parent.style.positionAnchor='--root';
    parent.setAttribute('role','menu');
    const parentAnchor=document.createElement('span');
    parentAnchor.id='parentAnchor';parentAnchor.style.anchorName='--dsh-submenu-parent-fixture';
    parent.append(parentAnchor);
    const submenu=document.createElement('div');
    submenu.className='fixture rebuilt-child';
    submenu.dataset.menuMaterial='translucent';submenu.dataset.submenuLayout='side';
    submenu.setAttribute('role','menu');
    submenu.style.cssText='width:140px;--dsh-menu-anchor:--dsh-menu-child;--dsh-submenu-parent:--dsh-submenu-parent-fixture;--dsh-submenu-row-offset:20px;--dsh-submenu-height:76px';
    const modelAnchor=document.createElement('button');
    modelAnchor.id='model-trigger';modelAnchor.setAttribute('aria-haspopup','menu');modelAnchor.setAttribute('aria-controls','model-menu');
    modelAnchor.style.setProperty('--dsh-model-anchor','--dsh-model-fixture');
    const model=document.createElement('div');
    model.className='fixture rebuilt-model';model.id='model-menu';model.setAttribute('role','group');
    model.dataset.menuMaterial='translucent';
    model.style.cssText='--dsh-menu-anchor:--dsh-menu-model;--dsh-model-anchor:--dsh-model-fixture';
    document.body.append(anchor,parent,submenu,modelAnchor,model);
  });
  await localPopups.waitForFunction(()=>{
    const state=window.__dshAnchorCompatibility;
    const parent=document.querySelector('.rebuilt-parent').getBoundingClientRect();
    const child=document.querySelector('.rebuilt-child').getBoundingClientRect();
    const model=document.querySelector('#model-menu').getBoundingClientRect();
    return state.localTarget && !state.checks && parent.x===532 && parent.y===434 &&
      child.x===388 && child.y===454 && model.x===532 && model.y===316;
  });
  await localPopups.locator('.rebuilt-child').evaluate(node=>{node.dataset.submenuLayout='page';});
  await localPopups.waitForFunction(()=>{
    const rect=document.querySelector('.rebuilt-child').getBoundingClientRect();
    return rect.x===532 && rect.y===434 && rect.width===160;
  });
  result.rows.push({name:'local-model-menu-and-nested-menu-placement'});
  await localPopups.close();
  const agents=await browser.newPage({viewport:{width:800,height:600}});
  agents.setDefaultTimeout(5000);
  await agents.setContent(`<!doctype html><style>
    button{position:fixed;left:412.671875px;top:51px;width:90px;height:28px}
    [data-subagent-panel]{position:fixed;box-sizing:border-box;width:min(360px,calc(100vw - 32px));
      height:150px;--dsh-frame-overlay-top:calc(40px + 20px)}
    @keyframes spin {to{transform:rotate(360deg)}}
    @keyframes dash {0%,100%{stroke-dashoffset:0}50%{stroke-dashoffset:-6}}
    @media (prefers-reduced-motion:no-preference) {
      .motion{animation:spin 1.5s linear infinite}
      .arc{animation:dash 1.5s ease-in-out infinite}
    }
  </style><div data-subagent-action><button aria-haspopup="dialog">
    <svg class="_spinner_fixture" data-state="ongoing" aria-hidden="true" viewBox="0 0 24 24" width="14" height="14">
      <g class="motion"><circle r="9.5"/><circle class="arc" r="9.5"/></g>
    </svg>
  </button></div><svg data-state="ongoing" aria-hidden="true" viewBox="0 0 24 24">
    <g class="motion"></g></svg>`);
  await agents.addScriptTag({content:input.script});
  await agents.evaluate(()=>{
    const anchor=document.querySelector('button');
    anchor.style.anchorName='--dsh-subagents-r1a';
    const panel=document.createElement('div');
    panel.dataset.subagentPanel='true';
    panel.dataset.menuMaterial='translucent';
    panel.setAttribute('role','dialog');
    panel.style.setProperty('--dsh-menu-anchor','--dsh-menu-r7k');
    panel.style.positionAnchor=anchor.style.anchorName;
    document.body.append(panel);
  });
  async function checkAgents(x,y) {
    await agents.waitForFunction(([x,y])=>{
      const panel=document.querySelector('[data-subagent-panel]');
      const rect=panel.getBoundingClientRect(),state=window.__dshAnchorCompatibility;
      return panel.dataset.dshMenuPosition==='subagents' && !state.checks && !state.observers &&
        Math.abs(rect.x-x)<0.1 && Math.abs(rect.y-y)<0.1;
    },[x,y]);
  }
  await checkAgents(412.671875,84);
  assert.equal(await agents.evaluate(async()=>{
    let edits=0;
    const observer=new MutationObserver(records=>{edits+=records.length});
    observer.observe(document.querySelector('[data-subagent-panel]'),{attributeFilter:['style']});
    for(let i=0;i<6;i++){
      document.querySelector('button').className='update-'+i;
      await new Promise(requestAnimationFrame);
    }
    observer.disconnect();
    return edits;
  }),0,'fractional anchor coordinates should settle without repeated style writes');
  await agents.locator('button').evaluate(n=>{n.style.left='720px';n.style.top='500px';});
  await checkAgents(424,345);
  await agents.locator('button').evaluate(n=>{n.style.top='270px';});
  await agents.locator('[data-subagent-panel]').evaluate(n=>{n.style.height='400px';});
  await checkAgents(424,60);
  await agents.setViewportSize({width:340,height:600});
  await checkAgents(16,60);
  await agents.locator('[data-subagent-panel]').evaluate(n=>n.remove());
  await agents.waitForFunction(()=>!window.__dshAnchorCompatibility.localTarget);
  const spinnerAnimations=()=>agents.locator('button svg').evaluate(svg=>
    svg.getAnimations({subtree:true}).map(a=>[a.effect.target.localName,a.effect.getTiming().duration,
      getComputedStyle(a.effect.target).animationTimingFunction]));
  assert.deepEqual(await spinnerAnimations(),[['g',1500,'steps(18)'],['circle',1500,'steps(9)']]);
  assert.equal(await agents.locator('body > svg g').evaluate(g=>getComputedStyle(g).animationTimingFunction),'linear');
  await agents.emulateMedia({reducedMotion:'reduce'});
  assert.deepEqual(await spinnerAnimations(),[]);
  result.rows.push({name:'subagent-panel-placement-stable-writes-and-ongoing-motion'});
  await agents.close();
  const literals=await browser.newPage();
  await literals.setContent('<style>#paint{background:color-mix(in srgb,#ff0000,#0000ff)}</style><div id="paint">literal</div>');
  await literals.addScriptTag({content:input.script});
  await literals.waitForFunction(()=>getComputedStyle(document.querySelector('#paint')).backgroundColor==='rgb(128, 0, 128)');
  assert.deepEqual(await literals.evaluate(()=>{
    const {expressions,visited}=window[Symbol.for('deepseek-win7.host.color-mix')].current.facts;
    return {expressions,visited};
  }),{expressions:0,visited:0});
  result.rows.push({name:'literal-colors-are-transformed-without-scanning-elements'});
  const elevation=await browser.newPage();
  await elevation.setContent(`<style id="elevation">
    body{--dsw-elevation-stroke-color:red}
    body,body *{--dsw-elevation-stroke:0 0 0 0.5px var(--dsw-elevation-stroke-color);
    --dsw-elevation-panel:var(--dsw-elevation-stroke),0 3px 8px 0 black;
    --dsw-elevation-prominent:var(--dsw-elevation-stroke),0 4px 8px 0 black;
    --dsw-elevation-soft:var(--dsw-elevation-stroke),0 5px 8px 0 black}
    body[data-ds-dark-theme] .local{--dsw-elevation-stroke-color:blue}
    .local{--dsw-elevation-stroke-color:green}
    .surface,.surface::before{box-shadow:var(--dsw-elevation-panel)}
    .surface::before{content:'';display:block}
    </style><div class="local"><div id="local" class="surface"><div class="surface"></div></div></div>
    <div id="override" class="surface" style="--dsw-elevation-stroke:0 0 0 0.5px purple"><div class="surface"></div></div>`);
  const elevationValues=()=>elevation.evaluate(()=>[...document.querySelectorAll('.surface')].map(node=>[
    getComputedStyle(node).boxShadow,getComputedStyle(node,'::before').boxShadow,
    getComputedStyle(node).getPropertyValue('--dsw-elevation-stroke')]));
  const beforeElevation=await elevationValues();
  await elevation.evaluate(()=>document.body.dataset.dsDarkTheme='');
  const darkElevation=await elevationValues();
  await elevation.evaluate(()=>delete document.body.dataset.dsDarkTheme);
  await elevation.addScriptTag({content:input.script});
  await elevation.waitForFunction(()=>document.querySelector('#elevation').sheet.cssRules[1].selectorText.includes(':where('));
  assert.deepEqual(await elevationValues(),beforeElevation);
  await elevation.evaluate(()=>document.body.dataset.dsDarkTheme='');
  assert.deepEqual(await elevationValues(),darkElevation);
  assert.deepEqual(await elevation.evaluate(async()=>{
    const attribute='data-dsh-host-elevation-inline';
    const override=document.querySelector('#override');
    const child=override.firstElementChild;
    const colors=()=>[override.hasAttribute(attribute),getComputedStyle(child).getPropertyValue('--dsw-elevation-stroke').trim()];
    const samples=[colors()];
    override.style.cssText='top:15px';
    await Promise.resolve();
    samples.push(colors());
    override.style.setProperty('--dsw-elevation-stroke','0 0 0 0.5px purple');
    await Promise.resolve();
    samples.push(colors());
    const clone=override.cloneNode(true);
    clone.id='temporary';
    clone.removeAttribute(attribute);
    document.body.append(clone);
    await Promise.resolve();
    const added=clone.hasAttribute(attribute);
    clone.remove();
    await Promise.resolve();
    return [samples,added,clone.hasAttribute(attribute)];
  }),[[[true,'0 0 0 0.5px red'],[false,'0 0 0 0.5px red'],[true,'0 0 0 0.5px red']],true,false]);
  await elevation.evaluate(()=>{
    const plugin=document.createElement('style');plugin.id='plugin-elevation';
    plugin.textContent='#local {--dsw-elevation-stroke:0 0 0 0.5px orange}';document.head.append(plugin);
  });
  await elevation.waitForFunction(()=>document.querySelector('#elevation').sheet.cssRules[1].selectorText==='body, body *');
  const [pluginOverride,child] = await elevationValues();
  assert.match(pluginOverride[0],/rgb\(255, 165, 0\)/);
  assert.match(child[0],/rgb\(0, 0, 255\)/);
  await elevation.evaluate(()=>document.querySelector('#plugin-elevation').remove());
  await elevation.waitForFunction(()=>document.querySelector('#elevation').sheet.cssRules[1].selectorText.includes(':where('));
  assert.deepEqual(await elevationValues(),darkElevation);
  await elevation.evaluate(()=>window[Symbol.for('deepseek-win7.host.color-mix')].dispose());
  assert.equal(await elevation.locator('[data-dsh-host-elevation-inline]').count(),0);
  assert.equal(await elevation.locator('#elevation').evaluate(node=>node.sheet.cssRules[1].selectorText),'body, body *');
  await elevation.close();
  result.rows.push({name:'elevation-preserves-theme-pseudo-inline-and-plugin-overrides'});
  await literals.close();
  // Native capability detection leaves the CSSOM methods and state untouched.
  const native=await browser.newPage();await native.setContent('<div></div>');
  await native.evaluate(()=>{window.previousAnchorSetter=CSSStyleDeclaration.prototype.setProperty;
    const supports=CSS.supports.bind(CSS);CSS.supports=(...args)=>args[0]==='anchor-name: --dsh-native'||
      args[0]==='color'&&args[1]==='color-mix(in srgb, red, blue)'||supports(...args);});
  await native.addScriptTag({content:input.script});
  assert.equal(await native.evaluate(()=>!window.__dshAnchorCompatibility&&window.previousAnchorSetter===CSSStyleDeclaration.prototype.setProperty),true);
  const themePage=await browser.newPage();
  themePage.setDefaultTimeout(5000);
  const themeBundle=await fs.readFile(path.join(root,'packages/client/ui-theme/lib/client.js'),'utf8');
  const platform=themeBundle.match(/var design_platform_css_default=\x60([^\x60]+)\x60/);
  assert.ok(platform,'Review frozen theme extraction after an upstream update');
  await themePage.setContent('<button>Hover</button><input><div class="swatch"></div><main></main>');
  await themePage.addStyleTag({content:platform[1]});
  await themePage.addStyleTag({content:'.swatch{background:color-mix(in srgb, var(--dsw-alias-interactive-bg-hover) 50%, transparent)}'});
  await themePage.addScriptTag({content:input.script});
  const themeFacts=()=>themePage.evaluate(()=>window[Symbol.for('deepseek-win7.host.color-mix')].current.facts);
  const paint=async value=>themePage.waitForFunction(value=>
    getComputedStyle(document.querySelector('.swatch')).backgroundColor===value,value);
  // Chromium 108 serializes the alpha at 8-bit precision.
  const lightHover=await themePage.evaluate(()=>{
    const node=document.createElement('span');
    node.style.backgroundColor='rgba(38,49,72,0.02941176)';
    document.body.append(node);
    const color=getComputedStyle(node).backgroundColor;
    node.remove();
    return color;
  });
  await paint(lightHover);
  const before=await themeFacts();
  assert.ok(before.preparedHits>0 && before.cascaded>0);
  assert.deepEqual(before.interactionEvents,[]);
  await themePage.locator('button').hover();
  await themePage.locator('input').pressSequentially('hello');
  await themePage.evaluate(async()=>{
    const chunk=document.createElement('p');
    chunk.textContent='markdown';
    chunk.insertAdjacentHTML('beforeend','<span style="color:var(--shiki-token)"></span>'.repeat(100));
    document.querySelector('main').append(chunk);
    chunk.className='complete';
    for(let i=0;i<4;i++)await new Promise(requestAnimationFrame);
  });
  const after=await themeFacts();
  assert.equal(after.scopeQueries,before.scopeQueries,'Neutral interactions should not scan palette scopes');
  await themePage.evaluate(()=>{
    const group=document.createElement('div');
    group.id='highlight';
    group.innerHTML='<section style="color:var(--shiki-token); --dsw-alias-interactive-bg-hover/**/: #ff0000">'+
      '<div class="swatch"></div></section>';
    document.querySelector('main').append(group);
  });
  await themePage.waitForFunction(()=>getComputedStyle(document.querySelector('#highlight .swatch')).backgroundColor
    ==='rgba(255, 0, 0, 0.5)');
  await paint(lightHover);
  await themePage.locator('#highlight section').evaluate(node=>node.removeAttribute('style'));
  await themePage.waitForFunction(light=>getComputedStyle(document.querySelector('#highlight .swatch')).backgroundColor
    ===light,lightHover);
  await themePage.locator('#highlight section').evaluate(node=>
    node.setAttribute('style','--dsw-alias-interactive-bg-hover/**/: #0000ff'));
  await themePage.waitForFunction(()=>getComputedStyle(document.querySelector('#highlight .swatch')).backgroundColor
    ==='rgba(0, 0, 255, 0.5)');
  await themePage.locator('#highlight').evaluate(node=>node.remove());
  await themePage.waitForFunction(before=>
    window[Symbol.for('deepseek-win7.host.color-mix')].current.facts.cascaded===before,before.cascaded);
  await themePage.evaluate(()=>document.body.dataset.dsDarkTheme='');
  await paint('rgba(255, 255, 255, 0.04)');
  const swatch=themePage.locator('.swatch');
  await swatch.evaluate(node=>node.style.setProperty('--dsw-alias-interactive-bg-hover','#0000ff'));
  await paint('rgba(0, 0, 255, 0.5)');
  await swatch.evaluate(node=>node.style.removeProperty('--dsw-alias-interactive-bg-hover'));
  await paint('rgba(255, 255, 255, 0.04)');
  assert.equal((await themeFacts()).cascaded,before.cascaded);
  const override=await themePage.addStyleTag({content:'.swatch{--dsw-alias-interactive-bg-hover:#ff0000}'});
  await paint('rgba(255, 0, 0, 0.5)');
  await override.evaluate(node=>{node.textContent='.swatch{--dsw-alias-interactive-bg-hover:#00ff00}';});
  await paint('rgba(0, 255, 0, 0.5)');
  await override.evaluate(node=>node.remove());
  await paint('rgba(255, 255, 255, 0.04)');
  await themePage.evaluate(()=>delete document.body.dataset.dsDarkTheme);
  await paint(lightHover);
  const hoverSheet=await themePage.addStyleTag({content:'button:hover + input + .swatch{--dsw-alias-interactive-bg-hover:#ff0000}'});
  await themePage.locator('button').hover();
  await paint('rgba(255, 0, 0, 0.5)');
  assert.ok((await themeFacts()).interactionEvents.includes('pointerover'));
  await themePage.mouse.move(700,500);
  await paint(lightHover);
  await hoverSheet.evaluate(node=>node.remove());
  await themePage.waitForFunction(()=>window[Symbol.for('deepseek-win7.host.color-mix')].current.facts.interactionEvents.length===0);
  const fallbackTheme=await themePage.addStyleTag({content:'.swatch:focus{--ring:transparent}.swatch{background:color-mix(in srgb, var(--ring,var(--dsw-alias-state-business-primary)) 18%, transparent)}'});
  await swatch.evaluate(node=>node.tabIndex=0);
  await themePage.waitForFunction(light=>{
    const paint=getComputedStyle(document.querySelector('.swatch')).backgroundColor;
    return paint!==light && paint!=='rgba(0, 0, 0, 0)';
  },lightHover);
  const unfocused=await swatch.evaluate(node=>getComputedStyle(node).backgroundColor);
  const scopes=(await themeFacts()).scopeQueries;
  await swatch.focus();
  await paint('rgba(0, 0, 0, 0)');
  await themePage.locator('input').focus();
  await paint(unfocused);
  assert.equal((await themeFacts()).scopeQueries,scopes);
  await swatch.evaluate(node=>node.style.setProperty('--ring','#00ff00'));
  await paint('rgba(0, 255, 0, 0.18)');
  await swatch.evaluate(node=>node.style.removeProperty('--ring'));
  await paint(unfocused);
  const stable=await themeFacts();
  const menuColorsSeen=await themePage.evaluate(async()=>{
    const frames=async()=>{for(let i=0;i<3;i++)await new Promise(requestAnimationFrame);};
    const paints=new Set();
    for(let i=0;i<20;i++){
      const menu=document.createElement('button');
      menu.className='swatch';
      menu.dataset.menuMaterial='translucent';
      document.body.append(menu);
      menu.focus();
      await frames();
      paints.add(getComputedStyle(menu).backgroundColor);
      menu.remove();
      await frames();
    }
    return [...paints];
  });
  assert.deepEqual(menuColorsSeen,['rgba(0, 0, 0, 0)']);
  const settled=await themeFacts();
  for(const key of ['styleScans','scopeQueries','computedReads','tokenReads']){
    assert.equal(settled[key],stable[key],'Opening a covered portal must not increase '+key);
  }
  await fallbackTheme.evaluate(node=>node.remove());
  await paint(lightHover);
  const initialStyleCount=await themePage.locator('style').count();
  for(const color of ['#00ff00','#ff0000']){
    await themePage.evaluate(color=>{
      const tag=document.createElement('style');
      tag.dataset.pluginCss='dynamic/repeated.css';
      tag.textContent='.swatch{--dsw-alias-interactive-bg-hover:'+color+'}';
      document.head.append(tag);
    },color);
    await paint(color==='#00ff00'?'rgba(0, 255, 0, 0.5)':'rgba(255, 0, 0, 0.5)');
    await themePage.locator('[data-plugin-css="dynamic/repeated.css"]').evaluate(node=>node.remove());
    await paint(lightHover);
    assert.equal(await themePage.locator('style').count(),initialStyleCount);
    assert.equal((await themeFacts()).cascaded,before.cascaded);
  }
  result.rows.push({name:'frozen-theme-prepared-colors',before,after,final:await themeFacts()});
  await themePage.close();
  const inline=await browser.newPage();
  inline.setDefaultTimeout(5000);
  inline.on('pageerror',error=>result.errors.push(error.message));
  const trend='color-mix(in srgb, var(--color-neutral-500) 12%, transparent)';
  await inline.setContent('<style id="tokens">:root{--color-neutral-500:#646e78}.local{display:block}</style>'+
    '<section class="local"><div id="bar" style="background:'+trend+'!important"></div></section>');
  await inline.addScriptTag({content:input.script});
  const inlinePaint=async (id,expected)=>inline.waitForFunction(([id,expected])=>
    getComputedStyle(document.getElementById(id)).backgroundColor===expected,[id,expected]);
  const inlineFacts=()=>inline.evaluate(()=>window[Symbol.for('deepseek-win7.host.color-mix')].current.facts);
  await inlinePaint('bar','rgba(100, 110, 120, 0.12)');
  const trendBefore=await inlineFacts();
  await inline.evaluate(value=>{
    const group=document.createElement('div');
    const bar=document.createElement('div');
    bar.id='another';
    bar.style.background=value;
    group.append(bar);
    document.querySelector('.local').append(group);
  },trend);
  await inlinePaint('another','rgba(100, 110, 120, 0.12)');
  assert.equal((await inlineFacts()).styleScans,trendBefore.styleScans);
  // A nested declaration can rebind a color even if all preceding spans
  // merely reference variables. Keep escaped declarations on the CSSOM path.
  for(const key of ['--color-neutral-500',String.raw`--color-neutral-\35 00`]){
    await inline.evaluate(([value,key])=>{
      const group=document.createElement('div');
      group.id='nested';
      group.innerHTML='<span style="color:var(--shiki-token)"></span>'.repeat(100)+
        '<section style="display:block; '+key+':#ff0000"><div id="sample" style="background:'+value+'"></div></section>';
      document.body.append(group);
    },[trend,key]);
    await inlinePaint('sample','rgba(255, 0, 0, 0.12)');
    await inline.locator('#nested').evaluate(node=>node.remove());
    await inlinePaint('bar','rgba(100, 110, 120, 0.12)');
  }
  await inline.evaluate(()=>document.querySelector('#tokens').sheet.cssRules[1].style.setProperty('--color-neutral-500','#b4bec8'));
  await inlinePaint('another','rgba(180, 190, 200, 0.12)');
  await inlinePaint('bar','rgba(180, 190, 200, 0.12)');
  const rebound=await inlineFacts();
  assert.ok(rebound.sheetWalks>trendBefore.sheetWalks && rebound.sheetHits>trendBefore.sheetHits);
  await inline.evaluate(()=>document.querySelector('#tokens').sheet.cssRules[1].style.removeProperty('--color-neutral-500'));
  await inlinePaint('bar','rgba(100, 110, 120, 0.12)');
  await inline.evaluate(()=>{
    window.detached=document.querySelector('#bar');
    window.detached.remove();
    document.querySelector('#another').style.background='red';
  });
  await inline.waitForFunction(()=>!window[Symbol.for('deepseek-win7.host.color-mix')].current.facts.expressions);
  assert.equal((await inlineFacts()).inlineElements,0);
  assert.equal(await inline.evaluate(()=>window.detached.style.background),trend);
  await inline.evaluate(()=>document.body.append(window.detached));
  await inlinePaint('bar','rgba(100, 110, 120, 0.12)');
  const restored=await inline.evaluate(()=>{
    window[Symbol.for('deepseek-win7.host.color-mix')].dispose();
    const style=window.detached.style;
    return [style.background,style.getPropertyPriority('background'),document.querySelector('#another').style.background];
  });
  assert.deepEqual(restored,[trend,'important','red']);
  result.rows.push({name:'inline-plugin-mix-and-sheet-reuse',trendBefore,rebound,restored});
  await inline.close();
  const colors=await browser.newPage();
  await colors.setContent(`<style id="palette-sheet">
    :root{--paint:#ff0000;--edge:#000000}
    #local{container-type:inline-size;width:160px}
    @container (min-width:140px){#palette{--paint:#00ff00}}
    .swatch{background:color-mix(in srgb,var(--paint),#0000ff);color:color-mix(in srgb,var(--edge),#ffffff)}
    #minified{--alpha:#0000ff80;background:color-mix(in srgb,var(--alpha)50%,white)}
    #empty:empty{--paint:#00ff00}
    #relational:has(.selected){--paint:#00ff00}
    #flex{display:flex;width:240px}
    #measure{flex:1;container-type:inline-size}
    @container (min-width:140px){#sized{--paint:#00ff00}}
  </style><style id="alias-sheet">#alias{--paint:var(--indirect);--indirect:#ff0000}</style>
    <section id="local"><div id="palette" class="swatch"><span class="swatch">text</span></div></section>
    <div id="minified"></div><div id="empty" class="swatch">full</div><div id="relational" class="swatch"><span></span></div>
    <div id="alias" class="swatch"></div><div id="neutral">${'<span>history</span>'.repeat(250)}</div>
    <div id="flex"><span>short</span><section id="measure"><div id="sized" class="swatch">sized</div></section></div>`);
  await colors.evaluate(()=>{
    window.originalDisabledSetter=Object.getOwnPropertyDescriptor(StyleSheet.prototype,'disabled').set;
    window.disabledPolls=0;
    const nextFrame=requestAnimationFrame;
    window.requestAnimationFrame=callback=>{
      if(callback.name==='watchDisabled')window.disabledPolls++;
      return nextFrame(callback);
    };
  });
  await colors.addScriptTag({content:input.script});
  async function checkPalette(color, owned) {
    await colors.waitForFunction(({color,owned})=>{
      const parent=document.querySelector('#palette'),child=parent.firstElementChild;
      const hasGenerated=node=>Array.from(node.style).some(name=>name.startsWith('--dsh-host-mix-'));
      return hasGenerated(parent)===owned && !hasGenerated(child) &&
        [parent,child].every(node=>getComputedStyle(node).backgroundColor===color);
    },{color,owned});
  }
  await checkPalette('rgb(0, 128, 128)',true);
  assert.equal(await colors.evaluate(()=>{
    const {visited,indexedScopes}=window[Symbol.for('deepseek-win7.host.color-mix')].current.facts;
    return indexedScopes && visited<20;
  }),true);
  await colors.locator('#relational span').evaluate(node=>{node.className='selected';});
  await colors.waitForFunction(()=>getComputedStyle(document.querySelector('#relational')).backgroundColor==='rgb(0, 128, 128)');
  await colors.locator('#relational span').evaluate(node=>{node.className='';});
  await colors.waitForFunction(()=>getComputedStyle(document.querySelector('#relational')).backgroundColor==='rgb(128, 0, 128)');
  await colors.waitForFunction(()=>getComputedStyle(document.querySelector('#alias')).backgroundColor==='rgb(128, 0, 128)');
  await colors.locator('#alias-sheet').evaluate(node=>{
    node.sheet.cssRules[0].style.setProperty('--indirect','#00ff00');
  });
  await colors.waitForFunction(()=>getComputedStyle(document.querySelector('#alias')).backgroundColor==='rgb(0, 128, 128)');
  await colors.locator('#palette-sheet').evaluate(node=>{
    node.sheet.insertRule('#neutral {width:100%}',node.sheet.cssRules.length);
    node.sheet.cssRules[node.sheet.cssRules.length-1].style.setProperty('--paint','#00ff00');
  });
  await colors.locator('#neutral span').first().evaluate(node=>{node.className='swatch';});
  await colors.waitForFunction(()=>getComputedStyle(document.querySelector('#neutral span')).backgroundColor==='rgb(0, 128, 128)');
  assert.deepEqual(await colors.locator('#palette').evaluate(node=>({
    color:getComputedStyle(node).color,
    own:[...node.style].filter(name=>name.startsWith('--dsh-host-mix-')).length,
  })),{color:'rgb(128, 128, 128)',own:1});
  assert.equal(await colors.locator('#minified').evaluate(node=>getComputedStyle(node).backgroundColor),'rgba(170, 170, 255, 0.75)');
  const work=()=>colors.evaluate(()=>{
    const {styleScans,paletteResolutions}=window[Symbol.for('deepseek-win7.host.color-mix')].current.facts;
    return {styleScans,paletteResolutions};
  });
  const refreshes=()=>colors.evaluate(()=>window[Symbol.for('deepseek-win7.host.color-mix')].current.facts.refreshes);
  await colors.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
  const initialWork=await work();
  const initialRefreshes=await refreshes();
  await colors.evaluate(async()=>{
    document.querySelector('.swatch span').firstChild.data='updated';
    await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
  });
  assert.deepEqual(await work(),initialWork,'Unchanged styles and palettes must be reused across frames');
  assert.equal(await refreshes(),initialRefreshes,'Ordinary text edits must not scan the document');
  assert.equal(await colors.evaluate(async()=>{
    const {facts}=window[Symbol.for('deepseek-win7.host.color-mix')].current;
    const {unchangedScopes,scopeQueries,computedReads}=facts;
    document.querySelector('#neutral').append(document.createElement('span'));
    await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
    return facts.unchangedScopes>unchangedScopes && facts.visited===0 &&
      facts.scopeQueries>scopeQueries && facts.computedReads===computedReads;
  }),true,'Adding neutral markup must skip computed palette reads');
  await colors.locator('#empty').evaluate(node=>{node.firstChild.data='';});
  await colors.waitForFunction(()=>getComputedStyle(document.querySelector('#empty')).backgroundColor==='rgb(0, 128, 128)');
  await colors.locator('#flex span').evaluate(node=>{node.firstChild.data='A considerably longer piece of text';});
  await colors.waitForFunction(()=>getComputedStyle(document.querySelector('#sized')).backgroundColor==='rgb(128, 0, 128)');
  assert.equal(await colors.evaluate(()=>window.disabledPolls),0);
  await colors.locator('#palette-sheet').evaluate(node=>{node.sheet.disabled=true;});
  await colors.waitForFunction(()=>getComputedStyle(document.querySelector('.swatch')).backgroundColor==='rgba(0, 0, 0, 0)');
  await colors.locator('#palette-sheet').evaluate(node=>{node.sheet.disabled=false;});
  await checkPalette('rgb(0, 128, 128)',true);
  await colors.locator('#local').evaluate(node=>{node.style.width='100px';});
  await checkPalette('rgb(128, 0, 128)',false);
  await colors.locator('#local').evaluate(node=>{node.style.width='160px';});
  await checkPalette('rgb(0, 128, 128)',true);
  function insertRule(node) {
    const sheet=node.sheet;
    return sheet.insertRule('#palette{--paint:#ff0000!important}',sheet.cssRules.length);
  }
  const ruleIndex=await colors.locator('#palette-sheet').evaluate(insertRule);
  await checkPalette('rgb(128, 0, 128)',false);
  await colors.locator('#palette-sheet').evaluate((node,index)=>{node.sheet.deleteRule(index);},ruleIndex);
  await checkPalette('rgb(0, 128, 128)',true);
  assert.equal(await colors.evaluate(()=>{
    window[Symbol.for('deepseek-win7.host.color-mix')].dispose();
    return Object.getOwnPropertyDescriptor(StyleSheet.prototype,'disabled').set===window.originalDisabledSetter;
  }),true);
  result.rows.push({name:'inherited-color-palette'});
  await colors.close();
  const history=await browser.newPage({viewport:{width:760,height:500}});
  await history.setContent(`<style>
    [data-conversation-scroll]{width:600px;height:400px;overflow:auto}
    article{padding:8px;border:1px solid;margin:8px 0}
  </style><div data-conversation-scroll><main data-chat-flow>
    ${Array.from({length:60},(_,i)=>`<article data-chat-flow-key="row-${i}" data-chat-turn="${i}"
      data-chat-flow-kind="user"><span>${'History text for wrapping. '.repeat(10)}</span>
      ${i===1?'<iframe title="Rich content"></iframe>':i===2?'<div class="md-table-wide">Wide table</div>':''}</article>`).join('')}
    </main></div>`);
  const readHistory=()=>history.evaluate(()=>{
    const scroll=document.querySelector('[data-conversation-scroll]');
    return {height:scroll.scrollHeight,top:scroll.scrollTop};
  });
  await history.evaluate(()=>{const scroll=document.querySelector('[data-conversation-scroll]');scroll.scrollTop=scroll.scrollHeight;});
  const initialHistory=await readHistory();
  await history.addScriptTag({content:input.script});
  await history.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
  assert.deepEqual(await readHistory(),initialHistory,'Compatibility injection preserves the history height and scroll position');
  assert.equal(await history.locator('[data-chat-flow-key]').evaluateAll(rows=>
    rows.every(row=>getComputedStyle(row).contentVisibility==='visible')),true,
    'Legacy scrolling must not trigger repeated offscreen row layout');
  await history.locator('[data-chat-flow-key="row-20"]').evaluate(row=>row.scrollIntoView({block:'center'}));
  assert.equal(await history.locator('[data-chat-flow-key="row-20"] span').evaluate(span=>{
    const box=span.getBoundingClientRect();
    return box.height>0 && box.top>0 && box.bottom<400;
  }),true,'Jumping to historical content must reveal the original text');
  const earlierRow=history.locator('[data-chat-flow-key="row-0"]');
  const originalSize=await earlierRow.evaluate(row=>row.getBoundingClientRect().height);
  await history.locator('[data-conversation-scroll]').evaluate(scroll=>{scroll.style.width='360px';});
  assert.ok(await earlierRow.evaluate(row=>row.getBoundingClientRect().height)>originalSize,
    'Offscreen history must rewrap when the scrollport narrows');
  result.rows.push({name:'history-scroll-jump-and-resize'});
  await history.close();
  const conversation=await browser.newPage();
  await conversation.setContent(`<style id="conversation-rules">
    .conversation:has([data-conversation-composer-overlay]) .composer{padding:12px}
    .conversation[data-active] .composer{padding:16px}
    [data-conversation-scroll]:has(.chat){overscroll-behavior-y:none}
    [data-conversation-scroll]:has(.chat[data-chat-following-tail]){overflow-anchor:none}
    [data-conversation-scroll]:has(.unrelated){color:rgb(20,30,40)}
  </style><section class="conversation" data-active>
    <div data-conversation-scroll><main class="chat" data-chat-following-tail><div data-chat-flow></div></main></div>
    <div class="composer" data-conversation-composer-overlay></div>
  </section>`);
  await conversation.addScriptTag({content:input.script});
  const readConversation=()=>conversation.evaluate(()=>{
    const scroll=getComputedStyle(document.querySelector('[data-conversation-scroll]'));
    const composer=getComputedStyle(document.querySelector('.composer'));
    return [scroll.overscrollBehaviorY,scroll.overflowAnchor,composer.paddingTop];
  });
  assert.deepEqual(await readConversation(),['none','none','16px']);
  assert.equal(await conversation.locator('#conversation-rules').evaluate(style=>
    [...style.sheet.cssRules].filter(rule=>rule.selectorText.includes(':has(')).length),1);
  await conversation.evaluate(()=>{
    document.querySelector('.conversation').removeAttribute('data-active');
    document.querySelector('.chat').removeAttribute('data-chat-following-tail');
  });
  assert.deepEqual(await readConversation(),['none','auto','12px']);
  await conversation.evaluate(()=>{
    document.querySelector('.composer').removeAttribute('data-conversation-composer-overlay');
    document.querySelector('.chat').remove();
  });
  assert.deepEqual(await readConversation(),['auto','auto','0px']);
  await conversation.evaluate(()=>{
    const chat=document.createElement('main');
    chat.className='chat';
    chat.setAttribute('data-chat-following-tail','');
    document.querySelector('[data-conversation-scroll]').append(chat);
  });
  assert.deepEqual(await readConversation(),['none','none','0px']);
  const scroll=conversation.locator('[data-conversation-scroll]');
  const otherRule='[data-conversation-scroll]:has(.other){overscroll-behavior-y:none;color:rgb(1,2,3)}';
  const extra=await conversation.addStyleTag({content:otherRule});
  const scrollStyle=()=>scroll.evaluate(node=>{
    const style=getComputedStyle(node);
    return [style.color,style.overscrollBehaviorY,style.overflowAnchor];
  });
  assert.deepEqual(await scrollStyle(),['rgb(0, 0, 0)','none','none']);
  await scroll.locator('main').evaluate(node=>{node.className='other';});
  assert.deepEqual(await scrollStyle(),['rgb(1, 2, 3)','none','auto']);
  await extra.evaluate(node=>{node.textContent=node.textContent.replace('.other','.newer');});
  assert.deepEqual(await scrollStyle(),['rgb(0, 0, 0)','auto','auto']);
  await scroll.evaluate(node=>{
    const branch=document.createElement('div');
    branch.id='branch';
    branch.innerHTML='<div class="newer"></div><div class="chat" data-chat-following-tail></div>';
    node.append(branch);
  });
  assert.deepEqual(await scrollStyle(),['rgb(1, 2, 3)','none','none']);
  await scroll.locator('#branch').evaluate(node=>node.remove());
  assert.deepEqual(await scrollStyle(),['rgb(0, 0, 0)','auto','auto']);
  await scroll.locator('main').evaluate(node=>{node.className='newer';});
  assert.deepEqual(await scrollStyle(),['rgb(1, 2, 3)','none','auto']);
  await extra.evaluate(node=>node.remove());
  assert.deepEqual(await scrollStyle(),['rgb(0, 0, 0)','auto','auto']);
  result.rows.push({name:'localized-conversation-predicates'});
  const slots=await conversation.evaluate(async()=>{
    const style=document.createElement('style');
    style.textContent=`
      .entry:has(> [data-slot="conversation.chat.node"]:empty){padding-top:9px}
      .entry[data-other]{padding-top:1px}
      .entry:not(:has(> [data-slot="conversation.chat.node"]:empty)) ~ .next{margin-top:4px}
      .entry:has(> [data-slot="conversation.chat.node"] > [data-chat-steering-batch]){padding-left:5px}
      .entry:has(> [data-slot="conversation.chat.node"] > [data-chat-steering-batch="start"]){padding-right:6px}
      .entry:has([data-chat-steering-batch]){padding-bottom:7px}`;
    const box=document.createElement('section');
    box.innerHTML='<div class="entry" data-other><div data-slot="conversation.chat.node"></div></div><div class="next"></div>';
    document.body.append(box);
    const row=box.firstChild,slot=row.firstChild;
    const read=async()=>{
      await Promise.resolve();
      const s=getComputedStyle(row);
      return [s.paddingTop,s.paddingLeft,s.paddingRight,s.paddingBottom,getComputedStyle(box.lastChild).marginTop];
    };
    document.head.append(style);
    const states=[await read()];
    const text=document.createTextNode(' ');
    slot.append(text);
    states.push(await read());
    text.data='';
    states.push(await read());
    const item=document.createElement('div');
    item.setAttribute('data-chat-steering-batch','start');
    slot.append(item);
    states.push(await read());
    item.setAttribute('data-chat-steering-batch','next');
    states.push(await read());
    const wrapper=document.createElement('div');
    slot.append(wrapper);
    wrapper.append(item);
    states.push(await read());
    slot.replaceChildren();
    slot.removeAttribute('data-slot');
    states.push(await read());
    slot.setAttribute('data-slot','conversation.chat.node');
    states.push(await read());
    const hasMarker=()=>row.hasAttribute('data-dsh-host-slot-empty');
    const localized=[...style.sheet.cssRules].filter(r=>r.selectorText.includes(':has(')).length;
    const copy=row.cloneNode(true);
    copy.replaceChildren();
    document.body.append(copy);
    await Promise.resolve();
    const cloneClean=!copy.hasAttribute('data-dsh-host-slot-empty');
    const markers=[hasMarker()];
    box.remove();
    await Promise.resolve();
    markers.push(hasMarker());
    document.body.append(box);
    await Promise.resolve();
    markers.push(hasMarker());
    const second=style.cloneNode(true);
    document.head.append(second);
    await Promise.resolve();
    style.remove();
    await Promise.resolve();
    markers.push(hasMarker());
    second.textContent='.entry{color:red}';
    await Promise.resolve();
    markers.push(hasMarker());
    return {states,localized,cloneClean,markers};
  });
  const empty=['9px','0px','0px','0px','0px'],normal=['1px','0px','0px','0px','4px'];
  assert.deepEqual(slots,{states:[empty,normal,empty,['1px','5px','6px','7px','4px'],
    ['1px','5px','0px','7px','4px'],['1px','0px','0px','7px','4px'],normal,empty],
    localized:1,cloneClean:true,markers:[true,false,true,true,false]});
  result.rows.push({name:'localized-chat-slot-states'});
  const authored=':is([data-chat-flow-kind="user"], [data-chat-flow-kind="steering"])';
  const actions=await conversation.addStyleTag({content:`
    ${authored}:has(~ ${authored}) button {opacity:0}
    ${authored}:has(~ ${authored}):is(:hover,:focus-within) button {opacity:1}
    [data-chat-flow-kind] button {opacity:.5}
  `});
  await conversation.evaluate(()=>{
    const list=document.createElement('section');
    list.id='messages';
    list.innerHTML='<div data-chat-flow-kind="user"><button>First</button></div><div></div>'+
      '<div data-chat-flow-kind="steering"><button>Last</button></div>';
    document.body.append(list);
  });
  const buttons=conversation.locator('#messages button');
  const opacity=()=>buttons.evaluateAll(nodes=>nodes.map(node=>getComputedStyle(node).opacity));
  await conversation.mouse.move(1200,700);
  assert.deepEqual(await opacity(),['0','0.5']);
  await buttons.first().hover();
  assert.deepEqual(await opacity(),['1','0.5']);
  await buttons.first().focus();
  await conversation.mouse.move(1200,700);
  assert.deepEqual(await opacity(),['1','0.5']);
  await buttons.first().evaluate(el=>el.blur());
  await conversation.locator('#messages').evaluate(el=>el.prepend(el.lastChild));
  assert.deepEqual(await opacity(),['0','0.5']);
  await buttons.first().evaluate(el=>el.parentElement.dataset.chatFlowKind='assistant');
  assert.deepEqual(await opacity(),['0.5','0.5']);
  await buttons.first().evaluate(el=>el.parentElement.dataset.chatFlowKind='user');
  assert.equal(await conversation.locator('[data-dsh-host-earlier-message]').count(),1);
  await actions.evaluate(el=>el.remove());
  assert.equal(await conversation.locator('[data-dsh-host-earlier-message]').count(),0);
  result.rows.push({name:'localized-earlier-message-actions'});
  await conversation.close();
  const menuColors=await browser.newPage();
  await menuColors.setContent(`<style>
    body{--ink:#ff0000} body[data-ds-dark-theme]{--ink:#00ff00}
    .mixed{background:color-mix(in srgb,var(--ink),#0000ff)}
  </style><button aria-haspopup="menu">More</button><div class="mixed" id="reference"></div>`);
  await menuColors.addScriptTag({content:input.script});
  await menuColors.waitForFunction(()=>getComputedStyle(document.querySelector('#reference')).backgroundColor==='rgb(128, 0, 128)');
  assert.deepEqual(await menuColors.evaluate(async()=>{
    const {facts}=window[Symbol.for('deepseek-win7.host.color-mix')].current;
    const before=facts.refreshes;
    const menu=document.createElement('div');
    menu.className='mixed'; menu.setAttribute('data-menu-material','translucent');
    menu.style.setProperty('--ink','#ffffff');
    document.body.append(menu);
    await new Promise(done=>requestAnimationFrame(done));
    return {scans:facts.refreshes-before,firstColor:getComputedStyle(menu).backgroundColor};
  }),{scans:0,firstColor:'rgb(128, 0, 128)'});
  await menuColors.waitForFunction(()=>getComputedStyle(document.querySelector('[data-menu-material]')).backgroundColor==='rgb(128, 128, 255)');
  assert.equal(await menuColors.evaluate(async()=>{
    document.querySelector('button').focus();
    document.body.setAttribute('data-ds-dark-theme','');
    await Promise.resolve();
    await new Promise(done=>requestAnimationFrame(done));
    return getComputedStyle(document.querySelector('#reference')).backgroundColor;
  }),'rgb(0, 128, 128)');
  result.rows.push({name:'menu-inherits-first-frame-and-theme-update-takes-priority'});
  await menuColors.close();
  const focus = await browser.newPage();
  await focus.setContent('<button>Action</button><input value="Editable">');
  await focus.addScriptTag({content:input.script});
  await focus.evaluate(()=>{
    const style = document.createElement('style');
    style.textContent = `:focus-visible{outline:2px solid rgb(65,118,230)}
      html[data-input-modality=pointer] body :focus-visible:not(:read-write){--dsw-focus-ring-color:transparent;outline-color:rgba(0,0,0,0)}`;
    document.head.append(style);
  });
  await focus.keyboard.press('Tab');
  const color = label => focus.locator(label).evaluate(node=>getComputedStyle(node).outlineColor);
  assert.equal(await color('button'),'rgb(65, 118, 230)');
  await focus.evaluate(()=>{document.documentElement.dataset.inputModality='pointer';});
  await focus.waitForFunction(()=>document.activeElement.hasAttribute('data-dsh-pointer-focus'));
  assert.equal(await color('button'),'rgba(0, 0, 0, 0)');
  await focus.locator('input').focus();
  assert.equal(await color('input'),'rgb(65, 118, 230)');
  assert.equal(await focus.locator('button').getAttribute('data-dsh-pointer-focus'),null);
  await focus.evaluate(()=>{document.documentElement.dataset.inputModality='keyboard';});
  assert.equal(await focus.locator('[data-dsh-pointer-focus]').count(),0);
  result.rows.push({name:'legacy-focus-mode-localizes-the-pinned-rule-and-preserves-editable-feedback'});
  await focus.close();
  if(modernExecutable){
    const modern=await chromium.launch({executablePath:modernExecutable,headless:true});
    try{
      const modernPage=await modern.newPage();
      await modernPage.setContent('<style>body{color:color-mix(in srgb,red,blue)}</style>');
      await modernPage.evaluate(()=>{
        window.nativeStyleSetter=CSSStyleDeclaration.prototype.setProperty;
        window.nativeDisabledSetter=Object.getOwnPropertyDescriptor(StyleSheet.prototype,'disabled').set;
        window.nativeAppendToBody=document.body.appendChild;
      });
      await modernPage.addScriptTag({content:input.script});
      const native=await modernPage.evaluate(()=>({
        color:CSS.supports('color','color-mix(in srgb,red,blue)'),
        anchor:CSS.supports('anchor-name: --dsh-native'),
        unchanged:CSSStyleDeclaration.prototype.setProperty===window.nativeStyleSetter &&
          document.body.appendChild===window.nativeAppendToBody &&
          Object.getOwnPropertyDescriptor(StyleSheet.prototype,'disabled').set===window.nativeDisabledSetter &&
          !window.__dshAnchorCompatibility && !window[Symbol.for('deepseek-win7.host.color-mix')],
      }));
      assert.deepEqual(native,{color:true,anchor:true,unchanged:true});
      result.rows.push({name:'modern-native-css',version:modern.version()});
      await checkPinnedPanels(source,browser,modern,input.script,result.rows);
    }finally{await modern.close();}
  }else await checkPinnedPanels(source,browser,null,input.script,result.rows);
  result.passed=true;
}catch(error){result.failure=error.stack;}
finally{await browser.close();await fs.writeFile(path.join(out,'observations.json'),JSON.stringify(result,null,2));}
console.log(JSON.stringify({passed:result.passed,rows:result.rows.length,errors:result.errors,failure:result.failure}));
if(!result.passed)process.exitCode=1;
