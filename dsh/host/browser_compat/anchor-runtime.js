/* Host-owned adapter for dynamic React portals in browsers without CSS anchors.
 * Vendor rules are generated beside original styles; Source bundles stay intact.
 */
(function () {
  if (typeof document === 'undefined' || typeof CSS === 'undefined' ||
      CSS.supports('anchor-name: --dsh-native') || window.__dshAnchorCompatibility) return;
  const prototype = CSSStyleDeclaration.prototype;
  const set = prototype.setProperty, get = prototype.getPropertyValue;
  const remove = prototype.removeProperty, priority = prototype.getPropertyPriority;
  const names = {'anchor-name': '--dsh-compat-anchor-name', 'position-anchor': '--dsh-compat-position-anchor'};
  const variables = [...Object.values(names), '--dsh-menu-anchor', '--dsh-model-anchor', '--dsh-submenu-parent'];
  const managed = new RegExp('(?:^|;)\\s*(?:' + variables.join('|') + ')\\s*:');
  const managedStyles = variables.map(key => '[style*="' + key + '"]').join(',');
  const targets = '[style*="--dsh-compat-position-anchor"],' +
    '[style*="--dsh-model-anchor"][role="menu"],[style*="--dsh-model-anchor"][role="group"],[style*="--dsh-submenu-parent"]';
  const menuBackings = '[data-menu-backing][style*="--dsh-menu-anchor"]';
  // CSS module identities for the pinned SidebarRoot, independent of locale.
  const sidebarMenu = '.BB20QW_moreMenu[data-menu-material][role="menu"][data-anchor-side="bottom"][data-anchor-align="start"]:not([data-context-menu],[data-match-anchor-width],[data-menu-phase])';
  const sidebarAnchor = '.BB20QW_moreAnchor[style*="--dsh-compat-anchor-name"]';
  const localMarker = 'data-dsh-sidebar-menu-position';
  const localOffsets = ['--dsh-sidebar-menu-left', '--dsh-sidebar-menu-top'];
  let localMenu = null, localAnchor = null;
  const resizeObserver = typeof ResizeObserver === 'function' ? new ResizeObserver(schedule) : null;
  let frame = 0, alignmentFrame = 0, running = false, pending = false, last, generation = 0;
  const observeOptions = {subtree: true, childList: true, characterData: true, attributeOldValue: true,
    attributeFilter: ['style', 'class', 'role', 'href', 'rel', 'media', 'type', 'title', 'nonce', 'disabled',
      'data-platform', 'data-anchor-polyfill', 'data-anchor-side', 'data-anchor-align', 'data-menu-phase',
      'data-context-menu', 'data-match-anchor-width', 'dir', 'hidden']};
  const ids = new WeakMap(), sheetVersions = new WeakMap();
  let nextId = 0, nextSheetVersion = 0;
  const identity = node => {if (!ids.has(node)) ids.set(node, ++nextId); return ids.get(node);};
  const state = {checks: 0, idleChecksSkipped: 0, refreshes: 0, active: false, error: null, targets: 0, observers: 0,
    get localTarget() {return Boolean(localMenu);},
    get parseHits() {return dshAnchorVendor.parseStats.hits;},
    get parseMisses() {return dshAnchorVendor.parseStats.misses;}};
  const alignment = document.createElement('style');
  alignment.setAttribute('data-dsh-anchor-alignment', '');
  alignment.textContent = `
    [data-dsh-anchor-compat~="end-x"]{margin-left:auto!important;margin-right:0!important}
    [data-dsh-anchor-compat~="start-x"]{margin-left:0!important;margin-right:0!important}
    [data-dsh-anchor-compat~="center-x"]{margin-left:auto!important;margin-right:auto!important}
    [data-dsh-anchor-compat~="end-y"]{margin-top:auto!important;margin-bottom:0!important}
    [data-dsh-anchor-compat~="start-y"]{margin-top:0!important;margin-bottom:0!important}
    [data-dsh-anchor-compat~="center-y"]{margin-top:auto!important;margin-bottom:auto!important}`;
  alignment.textContent += '\n.BB20QW_moreMenu[' + localMarker +
    ']{left:var(--dsh-sidebar-menu-left);top:var(--dsh-sidebar-menu-top);right:auto;bottom:auto}';
  (document.head || document.documentElement).append(alignment);
  Object.defineProperty(window, '__dshAnchorCompatibility', {value: state});
  function schedule() {
    pending = true;
    if (!running && !frame) frame = requestAnimationFrame(refresh);
  }
  function scheduleAlignment() {
    if (alignmentFrame || !dshAnchorVendor.targets.size) return;
    alignmentFrame = requestAnimationFrame(() => {
      alignmentFrame = 0;
      for (const target of dshAnchorVendor.targets) dshAnchorVendor.align(target);
    });
  }
  prototype.setProperty = function (key, value, importance) {
    if (Object.hasOwn(names, key)) {set.call(this, names[key], value, importance); schedule(); return;}
    return set.call(this, key, value, importance);
  };
  prototype.getPropertyValue = function (key) {return get.call(this, names[key] || key);};
  prototype.getPropertyPriority = function (key) {return priority.call(this, names[key] || key);};
  prototype.removeProperty = function (key) {
    if (Object.hasOwn(names, key)) {const value = remove.call(this, names[key]); schedule(); return value;}
    return remove.call(this, key);
  };
  for (const [camel, key] of [['anchorName', 'anchor-name'], ['positionAnchor', 'position-anchor']]) {
    Object.defineProperty(prototype, camel, {configurable: true, enumerable: true,
      get() {return get.call(this, names[key]);},
      set(value) {this.setProperty(key, value);}});
  }
  function sheetVersion(node) {
    const source = node.href || node.textContent;
    const disabled = Boolean(node.disabled || node.sheet?.disabled);
    const previous = sheetVersions.get(node);
    if (previous && previous.source === source && previous.media === node.media &&
        previous.type === node.type && previous.disabled === disabled &&
        previous.title === node.title && previous.nonce === node.nonce) return previous.version;
    const version = ++nextSheetVersion;
    sheetVersions.set(node, {source, disabled, media: node.media, type: node.type,
      title: node.title, nonce: node.nonce, version});
    return version;
  }
  function signature() {
    state.checks++;
    const styles = Array.from(document.querySelectorAll('style:not([data-generated-by-polyfill]):not([data-dsh-color-mix-fallback]),link[rel~="stylesheet"]'));
    const anchors = Array.from(document.querySelectorAll(managedStyles)).filter(node =>
      managed.test(node.getAttribute('style')));
    return styles.map(sheetVersion).join(',') + '\n' +
      JSON.stringify(anchors.map(node => [identity(node), node.className, node.getAttribute('role'),
        ...variables.map(key => get.call(node.style, key))]));
  }
  function onViewportChange() {
    if (localMenu) schedule();
  }
  window.addEventListener('resize', onViewportChange);
  window.addEventListener('scroll', onViewportChange, true);
  window.visualViewport?.addEventListener('resize', onViewportChange);

  function clearLocalMenu() {
    if (!localMenu) return;
    resizeObserver?.disconnect();
    localMenu.removeAttribute(localMarker);
    for (const key of localOffsets) remove.call(localMenu.style, key);
    localMenu = null;
    localAnchor = null;
  }

  function positionSidebarMenu(menu) {
    if (!menu || menu.parentElement !== document.body ||
        document.documentElement.dataset.platform === 'darwin') return false;
    const name = get.call(menu.style, names['position-anchor']).trim();
    const anchor = Array.from(document.querySelectorAll(sidebarAnchor)).find(element =>
      name && get.call(element.style, names['anchor-name']).trim() === name);
    if (!anchor || !anchor.getClientRects().length) return false;
    const style = getComputedStyle(menu);
    const inset = get.call(style, '--dsh-frame-overlay-top').trim();
    if (style.position !== 'fixed' || style.direction !== 'ltr' ||
        (inset !== '' && !/^\d+(?:\.\d+)?px$/.test(inset))) return false;

    const rect = anchor.getBoundingClientRect();
    const {width, height} = menu.getBoundingClientRect();
    const {clientWidth, clientHeight} = document.documentElement;
    const margin = 12, gap = 4;
    const minimumTop = Math.max(margin, parseFloat(inset) || 0);
    const left = Math.max(margin, rect.left);
    const rightAligned = clientWidth - margin - width;
    const below = Math.max(minimumTop, rect.bottom + gap);
    const above = rect.top - gap - height;
    // The bottom/start CSS tries below, above and window-top placement.
    // For each row it tries start alignment before end alignment.
    const x = left <= rightAligned ? left : Math.max(margin, rightAligned);
    const y = below + height <= clientHeight - margin ? below :
      above >= minimumTop && above + height <= clientHeight - margin ? above : minimumTop;
    if (menu !== localMenu || anchor !== localAnchor) {
      clearLocalMenu();
      localMenu = menu;
      localAnchor = anchor;
      resizeObserver?.observe(menu);
      resizeObserver?.observe(anchor);
    }
    for (const [index, offset] of [x, y].entries()) {
      const key = localOffsets[index], value = offset + 'px';
      if (get.call(menu.style, key) !== value) set.call(menu.style, key, value);
    }
    if (!menu.hasAttribute(localMarker)) menu.setAttribute(localMarker, '');
    return true;
  }

  async function refresh() {
    frame = 0; pending = false;
    const positioned = document.querySelectorAll(targets);
    const candidate = positioned.length === 1 && positioned[0].matches(sidebarMenu) ? positioned[0] : null;
    const backing = (!positioned.length || candidate) && Array.from(document.querySelectorAll(menuBackings))
      .find(node => getComputedStyle(node).display !== 'none');
    // The vendor handles other anchors and overlapping targets as a group.
    if (!last && !backing && positionSidebarMenu(candidate)) {
      last = '';
      return;
    }
    clearLocalMenu();
    const target = positioned[0] || backing;
    // The next portal always resolves against the live styles. While the
    // previous result is inactive there is no generated positioning to update.
    if (!target && last === '') {
      state.idleChecksSkipped++;
      return;
    }
    const value = target ? signature() + '\n' + identity(target) : '';
    if (value === last) return;
    last = value; running = true; const turn = ++generation;
    cancelAnimationFrame(alignmentFrame); alignmentFrame = 0;
    try {
      dshAnchorVendor.reset();
      if (target) await dshAnchorVendor.apply({positionAreaContainingBlock: false});
      if (turn === generation) {
        state.refreshes++; state.active = !!target; state.error = null;
        state.targets = dshAnchorVendor.targets.size; state.observers = dshAnchorVendor.observers();
      }
    } catch (error) {
      state.error = String(error); console.error('Host CSS anchor compatibility failed', error);
    } finally {running = false; if (pending) schedule();}
  }
  const observer = new MutationObserver(records => {
    // A text edit can move a target, but only style text or element changes
    // can affect the inventory used by signature().
    if (records.some(record => {
      if (record.type === 'attributes') {
        // Vendor positioning writes do not change anchor bindings.
        if (record.attributeName !== 'style') return true;
        return managed.test(record.oldValue ?? '') || managed.test(record.target.getAttribute('style') ?? '');
      }
      if (record.type === 'characterData') return record.target.parentElement?.tagName === 'STYLE';
      if (record.target.tagName === 'STYLE') return true;
      return [...record.addedNodes, ...record.removedNodes].some(node => node.nodeType === Node.ELEMENT_NODE);
    })) schedule();
    scheduleAlignment();
  });
  observer.observe(document, observeOptions);
  document.addEventListener('load', event => {if (event.target instanceof HTMLLinkElement) schedule();}, true);
  window.addEventListener('pagehide', () => {
    observer.disconnect(); cancelAnimationFrame(frame); cancelAnimationFrame(alignmentFrame);
    clearLocalMenu();
    generation++; dshAnchorVendor.reset(); dshAnchorVendor.clearParseCache();
    frame = 0; alignmentFrame = 0; last = undefined; state.active = false; state.targets = 0; state.observers = 0;
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted) {
      observer.observe(document, observeOptions);
      schedule();
    }
  });
  schedule();
})();
