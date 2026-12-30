'use strict';
const {contextBridge,ipcRenderer}=require('electron');
if (location.protocol==='dsh-app:' && location.host==='app' && process.isMainFrame) {
  const subscribe=(channel,callback)=>{
    const listener=(_event,payload)=>callback(payload);
    ipcRenderer.on(channel,listener);
    return ()=>ipcRenderer.removeListener(channel,listener);
  };
  let pluginNavigationObserver;
  let pluginNavigationDeadline;
  const stopPluginNavigation=()=>{
    pluginNavigationObserver?.disconnect();
    clearTimeout(pluginNavigationDeadline);
  };
  ipcRenderer.on('dsh-desktop:open-plugins',()=>{
    stopPluginNavigation();
    // The pinned sidebar exposes Plugins as a fixed, labelled navigation button.
    const labels=new Set(['Plugins','插件','プラグイン','Complementos','Плагины','Plug-ins']);
    const open=()=>{
      const entry=Array.from(document.querySelectorAll('nav button[aria-label]'))
        .find(button=>labels.has(button.getAttribute('aria-label')));
      if(!entry)return false;
      stopPluginNavigation();
      entry.click();
      return true;
    };
    if(open())return;
    pluginNavigationObserver=new MutationObserver(open);
    pluginNavigationObserver.observe(document,{childList:true,subtree:true});
    pluginNavigationDeadline=setTimeout(stopPluginNavigation,10000);
  });
  window.addEventListener('pagehide',stopPluginNavigation,{once:true});
  const browser={
    acquire:workspace=>ipcRenderer.invoke('dsh-desktop:browser-acquire',workspace),
    release:lease=>ipcRenderer.invoke('dsh-desktop:browser-release',lease),
    onOpenRequested(lease,callback) {
      const listener=(_event,request)=>{if (request.lease===lease) callback(request.url);};
      ipcRenderer.on('dsh-desktop:browser-open-requested',listener);
      return ()=>ipcRenderer.removeListener('dsh-desktop:browser-open-requested',listener);
    },
  };
  contextBridge.exposeInMainWorld('dshDesktop',{protocolVersion:1,browser,
  deviceInfo:()=>ipcRenderer.invoke('dsh-desktop:device-info'),updates:{
    status:()=>ipcRenderer.invoke('dsh-desktop:updates-status'),
    open:()=>ipcRenderer.invoke('dsh-desktop:updates-open'),
    subscribe:callback=>subscribe('dsh-desktop:updates-presentation',callback),
  },shortcuts:{
    get:definitions=>ipcRenderer.invoke('dsh-desktop:shortcuts-get',definitions),
    edit:(edit,revision)=>ipcRenderer.invoke('dsh-desktop:shortcuts-edit',edit,revision),
    recording:active=>ipcRenderer.invoke('dsh-desktop:shortcuts-recording',active),
    subscribe:callback=>subscribe('dsh-desktop:shortcuts-changed',callback),
  },keyboard:{
    closeWindow:revision=>ipcRenderer.invoke('dsh-desktop:shortcuts-close-window',revision),
    subscribe:callback=>subscribe('dsh-desktop:shortcuts-input',callback),
  },fileActions:{
    save:request=>ipcRenderer.invoke('dsh-desktop:file-save',request),
    readClipboardImage:url=>ipcRenderer.invoke('dsh-desktop:clipboard-read-image',url),
  },fileDrag:{
    prepare:(source,requestId)=>ipcRenderer.invoke('dsh-desktop:drag-prepare',source,requestId),
    cancel:requestId=>{void ipcRenderer.invoke('dsh-desktop:drag-cancel',requestId).catch(console.error);},
    start:handle=>ipcRenderer.invoke('dsh-desktop:drag-start',handle),
    release:handle=>{void ipcRenderer.invoke('dsh-desktop:drag-release',handle).catch(console.error);},
  }});
  contextBridge.exposeInMainWorld('__DSH_DIRECTORY_PICKER__',{
    pick:()=>ipcRenderer.invoke('dsh-desktop:directory-pick'),
  });
  contextBridge.exposeInMainWorld('__DSH_LOCALE__',{
    read:()=>ipcRenderer.invoke('dsh-desktop:locale-bootstrap'),
    onChange:language=>{void ipcRenderer.invoke('dsh-desktop:locale-changed',language).catch(console.error);},
  });
  contextBridge.exposeInMainWorld('dshOnboarding',{
    hasApiKey:()=>ipcRenderer.invoke('dsh-desktop:onboarding-api-key'),
    setActive:active=>{void ipcRenderer.invoke('dsh-desktop:onboarding-active',active).catch(console.error);},
  });
  // Electron 22 exposes the backing path as File.path.
  contextBridge.exposeInMainWorld('__DSH_HOST_PATHS__',{
    pathFor:file=>file instanceof File && typeof file.path==='string' ? file.path : '',
  });
  const markPlatform=()=>{document.documentElement.dataset.platform=process.platform;};
  if (document.documentElement) markPlatform();
  else window.addEventListener('DOMContentLoaded',markPlatform,{once:true});
  ipcRenderer.on('dsh-desktop:window-fullscreen',(_event,fullscreen)=>{
    const root=document.documentElement;
    if (!root) return;
    if (fullscreen) root.dataset.fullscreen='true';
    else delete root.dataset.fullscreen;
  });
}
// In Blink 108 even a single app-region makes scrolling collect annotated
// regions through the document's whole layout tree. Keep the native caption
// hit map in its own scriptless document. The visible bar and notice stay in
// the app, with the original CSS as fallback on other runtimes.
function installCaption(root) {
  if (process.platform!=='win32'||process.versions.chrome?.split('.')[0]!=='108'||
      !navigator.windowControlsOverlay) return;
  const frame=document.createElement('iframe');
  frame.id='dsh-caption-regions';
  frame.tabIndex=-1;
  frame.setAttribute('aria-hidden','true');
  frame.setAttribute('sandbox','allow-same-origin');
  frame.style.cssText='position:fixed;top:0;left:0;width:100%;height:var(--dsh-windows-titlebar-height);border:0;pointer-events:none';
  document.body.append(frame);
  const caption=frame.contentDocument?.body;
  if (!caption) {frame.remove();return;}
  caption.style.cssText='margin:0;height:100vh;overflow:hidden';
  // Each document publishes a complete map. A no-drag in the parent can
  // overwrite the child's drag strip even if the button itself never moves.
  const controls='[data-sidebar-toggle], [data-shell-leading], button[class$="_newSession"]';
  const style=document.createElement('style');
  style.textContent=`
    [data-windows-titlebar] #root [class$="_frame"][style*="grid-template-columns"]::before,
    ${controls}, [data-copy-version], webview[data-sidebar-browser-frame],
    [class$="_onboardingOverlay"] :is([data-window-drag], [class$="_card"]),
    #dsh-win7-environment-notice {
      -webkit-app-region: initial !important;
    }`;
  document.head.append(style);
  let notice,buttons=[];
  const sync=()=>{
    const visible=root.hasAttribute('data-windows-titlebar')&&!root.hasAttribute('data-fullscreen');
    caption.style.webkitAppRegion=visible?'drag':'initial';
    buttons=Array.from(document.querySelectorAll(controls));
    const rects=[];
    if (visible) {
      const height=frame.clientHeight;
      for (const el of notice?[...buttons,notice]:buttons) {
        const rect=el.getBoundingClientRect();
        if (rect.width&&rect.height&&rect.top<height&&rect.bottom>0) rects.push(rect);
      }
    }
    while (caption.childElementCount>rects.length) caption.lastChild.remove();
    rects.forEach(({left,top,width,height},i)=>{
      const hole=caption.children[i]??caption.appendChild(caption.ownerDocument.createElement('div'));
      hole.style.cssText=`position:absolute;-webkit-app-region:no-drag;left:${left}px;top:${top}px;width:${width}px;height:${height}px`;
    });
  };
  const resize=new ResizeObserver(sync);
  resize.observe(frame);
  // The layout can appear after onboarding and can be replaced on reload.
  // Coalesce the commit that installs its controls before reading geometry.
  let scheduled;
  function schedule() {
    if (scheduled===undefined) scheduled=requestAnimationFrame(()=>{
      scheduled=undefined;
      sync();
    });
  }
  const states=new MutationObserver(records=>{
    if (records.some(r=>r.type==='attributes')||buttons.some(el=>!el.isConnected)||
        !buttons.length) schedule();
  });
  states.observe(root,{subtree:true,childList:true,attributeFilter:[
    'data-windows-titlebar','data-fullscreen','data-sidebar-collapsed','data-sidebar-drawer','data-animating'
  ]});
  // A transformed ancestor can temporarily rebase fixed sidebar buttons
  // without resizing them, including during responsive auto-collapse.
  const settled=event=>{if (buttons.some(el=>event.target.contains(el))) schedule();};
  document.addEventListener('animationend',settled,true);
  document.addEventListener('animationcancel',settled,true);
  navigator.windowControlsOverlay.addEventListener('geometrychange',schedule);
  window.addEventListener('pagehide',()=>{
    cancelAnimationFrame(scheduled);
    document.removeEventListener('animationend',settled,true);
    document.removeEventListener('animationcancel',settled,true);
    navigator.windowControlsOverlay.removeEventListener('geometrychange',schedule);
    states.disconnect();
    resize.disconnect();
    frame.remove();
    style.remove();
  },{once:true});
  return element=>{
    if (!frame.isConnected) return;
    if (notice) resize.unobserve(notice);
    notice=element;
    if (notice) resize.observe(notice);
    sync();
  };
}
window.addEventListener('DOMContentLoaded',async()=>{
  if(location.protocol!=='dsh-app:'||location.hostname!=='app'||window.top!==window)return;
  const root=document.documentElement;
  const captionNotice=installCaption(root);
  const syncOverlay=()=>{
    if (navigator.windowControlsOverlay.visible) root.dataset.windowsTitlebar='';
    else delete root.dataset.windowsTitlebar;
  };
  if (navigator.windowControlsOverlay) {
    root.style.setProperty('--dsh-windows-titlebar-height','40px');
    syncOverlay();
    navigator.windowControlsOverlay.addEventListener('geometrychange',syncOverlay);
  }
  const syncTheme=()=>{
    const theme=root.getAttribute('data-ds-theme-source');
    if (theme) ipcRenderer.invoke('dsh-desktop:theme-set',theme).catch(console.error);
  };
  const themeObserver=new MutationObserver(syncTheme);
  themeObserver.observe(root,{attributeFilter:['data-ds-theme-source']});
  syncTheme();
  window.addEventListener('pagehide',()=>{
    themeObserver.disconnect();
    navigator.windowControlsOverlay?.removeEventListener('geometrychange',syncOverlay);
  },{once:true});
  try{
    const state=await ipcRenderer.invoke('dsh-desktop:environment-get');
    if(!state.limitedShell||localStorage.getItem('dsh-win7-environment-dismissed')==='1')return;
    const chinese=state.locale==='zh-CN',notice=document.createElement('aside');
    notice.id='dsh-win7-environment-notice';notice.setAttribute('role','status');
    // Keep the notice inside the caption. Wrapping below it intercepts clicks
    // on the conversation header, including the live agent and job buttons.
    const style=document.createElement('style');
    style.textContent=`
      #dsh-win7-environment-notice { display:none }
      html[data-windows-titlebar]:not([data-fullscreen]) #dsh-win7-environment-notice {
        --notice-end:max(160px, calc(100vw - env(titlebar-area-width, 100vw) + 8px));
        position:fixed; top:4px; left:96px; right:var(--notice-end); margin:0 auto; z-index:2147483647;
        width:max-content; max-width:calc(100vw - 96px - var(--notice-end));
        height:calc(var(--dsh-windows-titlebar-height) - 8px); box-sizing:border-box;
        display:flex; align-items:center; gap:6px; white-space:nowrap; -webkit-app-region:no-drag;
        padding:2px 4px 2px 10px; border:1px solid #82a7de; border-radius:8px;
        background:#eef5ff; color:#18314d; font:13px/18px "Segoe UI",sans-serif;
      }
      #dsh-win7-environment-notice span { overflow:hidden; text-overflow:ellipsis }
      #dsh-win7-environment-notice button {
        flex:none; height:24px; min-width:24px; padding:0 5px; border:0; border-radius:4px;
        background:transparent; color:#15529c; font:inherit; cursor:pointer;
      }
      #dsh-win7-environment-notice button:hover { background:#dbeaff }
      @media(max-width:720px) {
        #dsh-win7-environment-notice span { display:none }
      }`;
    const text=document.createElement('span');text.textContent=chinese?'基础环境可继续使用；升级 PowerShell 5.1 可改善终端与自动化兼容性。':'Basic use is available. PowerShell 5.1 improves terminal and automation compatibility. ';
    notice.title=text.textContent.trim();
    const guide=document.createElement('button');guide.textContent=chinese?'PowerShell 5.1 离线升级指南':'PowerShell 5.1 setup guide';guide.type='button';
    guide.addEventListener('click',()=>{ipcRenderer.invoke('dsh-desktop:setup-guide').catch(()=>{});});
    const close=document.createElement('button');close.textContent='×';close.type='button';close.setAttribute('aria-label',chinese?'关闭环境提示':'Dismiss environment notice');
    close.addEventListener('click',()=>{localStorage.setItem('dsh-win7-environment-dismissed','1');notice.remove();captionNotice?.(null);});
    notice.append(style,text,guide,close);document.body.append(notice);
    captionNotice?.(notice);
  }catch(error){console.error('Desktop environment notice:',error);}
},{once:true});
