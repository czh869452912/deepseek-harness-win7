/* Host-owned adapter for dynamic React portals in browsers without CSS anchors.
 * Vendor rules are generated beside original styles; Source bundles stay intact.
 */
(function () {
  if (typeof document === 'undefined' || typeof CSS === 'undefined' ||
      CSS.supports('anchor-name: --dsh-native') || window.__dshAnchorCompatibility) return;
  // Match the pinned focus rule in place, including its cascade specificity.
  // Changing the root input mode would otherwise invalidate the entire body.
  const root = document.documentElement;
  const modality = 'data-input-modality';
  const pointerFocus = 'data-dsh-pointer-focus';
  const globalFocusRule = /^html\[data-input-modality=(?:"pointer"|'pointer'|pointer)\] body :focus-visible:not\(:read-write\)$/;
  const focusSheets = new WeakSet();
  let markedFocus;
  function updatePointerFocus() {
    // document.activeElement also covers retargeted focus on a shadow host,
    // which is the element reachable by the original document selector.
    const active = document.activeElement;
    const next = active && active !== document.body && active !== root && root.getAttribute(modality) === 'pointer' ? active : null;
    if (next === markedFocus) return;
    markedFocus?.removeAttribute(pointerFocus);
    next?.setAttribute(pointerFocus, '');
    markedFocus = next;
  }
  function localizeFocusRules(rules) {
    for (const rule of rules) {
      if (globalFocusRule.test(rule.selectorText) &&
          rule.style.getPropertyValue('--dsw-focus-ring-color').trim() === 'transparent') {
        rule.selectorText = `html body [${pointerFocus}]:focus-visible:not(:read-write)`;
      } else if (rule instanceof CSSGroupingRule) localizeFocusRules(rule.cssRules);
    }
  }
  function localizeFocusSheet(sheet) {
    if (!sheet || focusSheets.has(sheet)) return;
    let rules;
    try {rules = sheet.cssRules;} catch {return;}
    focusSheets.add(sheet);
    localizeFocusRules(rules);
  }
  new MutationObserver(updatePointerFocus).observe(root, {attributes: true, attributeFilter: [modality]});
  document.addEventListener('focusin', updatePointerFocus, true);
  document.addEventListener('focusout', () => queueMicrotask(updatePointerFocus), true);
  for (const sheet of document.styleSheets) localizeFocusSheet(sheet);
  updatePointerFocus();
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
  const material = '[data-menu-material="translucent"]';
  const menuRole = '[role="menu"],[role="group"]';
  const modelTriggers = 'button[aria-haspopup="menu"][aria-controls][style*="--dsh-model-anchor"]';
  function anchorValue(element, name) {
    return get.call(element.style, name).trim();
  }
  function menuType(menu) {
    const position = anchorValue(menu, names['position-anchor']);
    if (menu.matches('[role="dialog"]') && position.startsWith('--dsh-stat-')) return 'statistics';
    if (!menu.matches(material) || !anchorValue(menu, '--dsh-menu-anchor').startsWith('--dsh-menu-')) return null;
    if (menu.matches(menuRole) && anchorValue(menu, '--dsh-model-anchor').startsWith('--dsh-model-')) return 'model';
    if (menu.matches('[role="menu"]') && anchorValue(menu, '--dsh-submenu-parent').startsWith('--dsh-submenu-parent-')) return 'child';
    if (position && menu.hasAttribute('data-anchor-side') && menu.hasAttribute('data-anchor-align')) return 'ordinary';
    return null;
  }
  // MenuSurface moves its already-mounted macOS backing to the
  // end of body in a layout effect. On other platforms this node has no box,
  // but moving it still invalidates styles across body in Chromium 108.
  const appendToBody = HTMLBodyElement.prototype.appendChild;
  Object.defineProperty(HTMLBodyElement.prototype, 'appendChild', {
    configurable: true, writable: true,
    value: function appendChild(node) {
      if (this === document.body && node instanceof HTMLDivElement && node.parentNode === this &&
          node.matches(menuBackings + '[aria-hidden="true"]') && anchorValue(node, '--dsh-menu-anchor').startsWith('--dsh-menu-') &&
          anchorValue(node, '--dsh-menu-enter') && anchorValue(node, '--dsh-menu-dismiss') &&
          document.documentElement.dataset.platform !== 'darwin') return node;
      return Reflect.apply(appendToBody, this, arguments);
    },
  });
  const localMarker = 'data-dsh-menu-position';
  const localOffsets = ['--dsh-local-menu-left', '--dsh-local-menu-top'];
  const localAnchorWidth = '--dsh-local-menu-anchor-width';
  const localMenus = new Map();
  const resizeObserver = typeof ResizeObserver === 'function' ? new ResizeObserver(schedule) : null;
  let frame = 0, alignmentFrame = 0, running = false, pending = false, last, generation = 0;
  const observeOptions = {subtree: true, childList: true, characterData: true, attributeOldValue: true,
    attributeFilter: ['style', 'class', 'role', 'href', 'rel', 'media', 'type', 'title', 'nonce', 'disabled',
      'data-platform', 'data-anchor-polyfill', 'data-anchor-side', 'data-anchor-align', 'data-menu-phase',
      'data-context-menu', 'data-contextual', 'data-menu-material', 'data-menu-backing', 'aria-hidden', 'aria-haspopup',
      'aria-controls', 'id', 'data-match-anchor-width', 'data-submenu-layout', 'dir', 'hidden']};
  const ids = new WeakMap(), sheetVersions = new WeakMap();
  let nextId = 0, nextSheetVersion = 0;
  const identity = node => {if (!ids.has(node)) ids.set(node, ++nextId); return ids.get(node);};
  const state = {documentQueries: 0, queryMatches: 0, vendorExits: 0, checks: 0, idleChecksSkipped: 0, refreshes: 0, active: false, error: null, targets: 0, observers: 0,
    get localTarget() {return localMenus.size > 0;},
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
  alignment.textContent += '\n[' + localMarker +
    ']{left:var(--dsh-local-menu-left)!important;top:var(--dsh-local-menu-top)!important;right:auto!important;bottom:auto!important}' +
    '\n[' + localMarker + '="ordinary"][data-match-anchor-width],[' + localMarker + '="child"][data-submenu-layout="page"]' +
    '{min-width:min(var(--dsh-local-menu-anchor-width), calc(100vw - 24px))}';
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
  function queryDocument(selector) {
    const matches = document.querySelectorAll(selector);
    state.documentQueries++;
    state.queryMatches += matches.length;
    return matches;
  }
  // Only inline bindings participate in local placement. Maintain them from
  // the existing observer, leaving document order to the vendor signature.
  const bindings = new Set();
  function indexBindings(node) {
    if (node.nodeType !== Node.ELEMENT_NODE || node.getRootNode() !== document) return;
    if (node.matches(managedStyles)) bindings.add(node);
    if (node.childElementCount) for (const child of node.querySelectorAll(managedStyles)) bindings.add(child);
  }
  function resetBindings() {
    bindings.clear();
    for (const node of queryDocument(managedStyles)) bindings.add(node);
  }
  function matching(selector) {
    return Array.from(bindings).filter(node => node.matches(selector));
  }
  function signature() {
    state.checks++;
    const styles = Array.from(queryDocument('style:not([data-generated-by-polyfill]):not([data-dsh-color-mix-fallback]),link[rel~="stylesheet"]'));
    const anchors = Array.from(queryDocument(managedStyles)).filter(node =>
      managed.test(node.getAttribute('style')));
    return styles.map(sheetVersion).join(',') + '\n' +
      JSON.stringify(anchors.map(node => [identity(node), node.className, node.getAttribute('role'),
        ...variables.map(key => get.call(node.style, key))]));
  }
  function onViewportChange() {
    if (localMenus.size) schedule();
  }
  window.addEventListener('resize', onViewportChange);
  window.addEventListener('scroll', onViewportChange, true);
  window.visualViewport?.addEventListener('resize', onViewportChange);

  function clearLocalMenu(menu) {
    menu.removeAttribute(localMarker);
    for (const key of localOffsets) remove.call(menu.style, key);
    remove.call(menu.style, localAnchorWidth);
    localMenus.delete(menu);
  }

  function localPlacement(rect, width, height, viewport, inset, side, align) {
    const margin = 12, gap = 4;
    const top = Math.max(margin, inset);
    const right = viewport.width - margin;
    const bottom = viewport.height - margin;
    const rightAligned = Math.max(margin, right - width);
    const below = Math.max(top, rect.bottom + gap);
    const above = Math.min(bottom, rect.top - gap) - height;
    const fits = (x, y) => x >= margin && x + width <= right && y >= top && y + height <= bottom;
    // Candidate order mirrors the pinned Menu.module.css position-try lists.
    if (side === 'right') {
      const rightOfAnchor = Math.max(margin, rect.right + gap);
      const leftOfAnchor = rect.left - gap - width;
      const alignTop = Math.max(top, rect.top);
      return [[rightOfAnchor, alignTop], [leftOfAnchor, alignTop], [rightAligned, below],
        [rightOfAnchor, top], [rightAligned, top]].find(([x, y]) => fits(x, y)) ?? [rightAligned, top];
    }
    const start = Math.max(margin, rect.left);
    const end = Math.min(right, rect.right) - width;
    const preferred = align === 'end' ? end : start;
    const wide = align === 'end' ? margin : rightAligned;
    return (side === 'top' ? [above, below, top] : [below, above, top])
      .flatMap(y => [[preferred, y], [wide, y]])
      .find(([x, y]) => fits(x, y)) ?? [wide, top];
  }

  function abovePlacement(rect, width, height, viewport, inset, model) {
    const margin = 12, gap = 8;
    const top = Math.max(margin, inset);
    const right = viewport.width - margin;
    const bottom = viewport.height - margin;
    const above = Math.min(bottom, rect.top - gap) - height;
    if (model) {
      const aligned = Math.min(viewport.width, rect.right) - width;
      return [Math.max(margin, aligned), Math.max(top, above)];
    }
    const left = Math.max(margin, rect.left);
    const wide = Math.max(margin, right - width);
    const below = Math.max(top, rect.bottom + gap);
    const fits = (x, y) => x >= margin && x + width <= right && y >= top && y + height <= bottom;
    // The statistics panel tries an above-aligned window before the opposite
    // side, followed by the two viewport-height candidates.
    return [[left, above], [wide, Math.max(top, above)], [left, below], [wide, below], [left, top], [wide, top]]
      .find(([x, y]) => fits(x, y)) ?? [wide, top];
  }

  function childPlacement(parent, width, viewport, inset, style, layout) {
    const top = Math.max(12, inset);
    if (layout === 'page') return [Math.max(12, parent.left), Math.max(top, parent.top)];
    const rowOffset = parseFloat(get.call(style, '--dsh-submenu-row-offset')) || 0;
    const height = parseFloat(get.call(style, '--dsh-submenu-height')) || 0;
    const left = parent.right + 4;
    return [left + width <= viewport.width - 12 ? left : parent.left - 4 - width,
      Math.max(top, Math.min(parent.top + rowOffset, viewport.height - 12 - height))];
  }

  function setLocalProperty(style, key, value) {
    if (get.call(style, key) !== value) {
      if (value === '') remove.call(style, key);
      else set.call(style, key, value);
    }
  }

  function positionLocalMenus(menus, probe = false) {
    const root = document.documentElement;
    if (root.dataset.platform === 'darwin') return false;
    const viewport = {width: root.clientWidth, height: root.clientHeight};
    const anchors = new Map();
    for (const anchor of bindings) {
      const name = get.call(anchor.style, names['anchor-name']).trim();
      if (name) anchors.set(name, anchors.has(name) ? null : anchor);
    }
    const modelAnchors = new Map();
    for (const anchor of matching(modelTriggers)) {
      const id = anchor.getAttribute('aria-controls');
      modelAnchors.set(id, modelAnchors.has(id) ? null : anchor);
    }
    const placements = new Map();
    const primary = [], children = [];
    for (const entry of menus) {
      (entry[1] === 'child' ? children : primary).push(entry);
    }
    for (const [menu, type] of [...primary, ...children]) {
      if (menu.parentElement !== document.body) return false;
      const model = type === 'model', statistics = type === 'statistics', child = type === 'child';
      const key = model ? '--dsh-model-anchor' : child ? '--dsh-submenu-parent' : names['position-anchor'];
      const name = anchorValue(menu, key);
      const anchor = model ? modelAnchors.get(menu.id) : anchors.get(name);
      const {anchorSide: side, anchorAlign: align} = menu.dataset;
      if (!anchor || !anchor.getClientRects().length) return false;
      if (model && anchorValue(anchor, key) !== name) return false;
      if (!model && !statistics && !child &&
          (!['top', 'bottom', 'right'].includes(side) || !['start', 'end'].includes(align))) return false;
      const style = getComputedStyle(menu);
      const contextual = menu.hasAttribute('data-context-menu') || menu.hasAttribute('data-contextual');
      const inset = contextual ? '' : get.call(style, '--dsh-frame-overlay-top').trim();
      if (style.position !== 'fixed' || style.direction !== 'ltr') return false;
      let top = 0;
      if (/^-?\d+(?:\.\d+)?px$/.test(inset)) top = parseFloat(inset);
      else if (inset) {
        // The desktop frame combines its title bar and gutter using calc().
        // Resolve absolute lengths only, leaving viewport-dependent values
        // to the vendor path that handles their full CSS geometry.
        try {top = CSSNumericValue.parse(inset).to('px').value;}
        catch {return false;}
      }
      if (!Number.isFinite(top)) return false;
      const {width, height} = menu.getBoundingClientRect();
      const rect = anchor.getBoundingClientRect();
      const layout = menu.dataset.submenuLayout;
      const matchWidth = menu.hasAttribute('data-match-anchor-width') || child && layout === 'page';
      const minimum = matchWidth ? Math.min(rect.width, Math.max(0, viewport.width - 24)) : null;
      const measuredWidth = minimum === null ? width : Math.max(width, minimum);
      let offsets;
      if (child) {
        const owner = anchor.closest(material);
        const parent = placements.get(owner);
        if (parent?.type !== 'ordinary') return false;
        const [left, topEdge] = parent.offsets;
        offsets = childPlacement({left, right: left + parent.width, top: topEdge},
          measuredWidth, viewport, top, style, layout);
      } else if (model || statistics) {
        offsets = abovePlacement(rect, width, height, viewport, top, model);
      } else {
        offsets = localPlacement(rect, measuredWidth, height, viewport, top, side, align);
      }
      placements.set(menu, {anchor, offsets, minimum, type, width: measuredWidth});
    }
    if (probe) return true;
    // Read every rectangle before writing coordinates so siblings share layout.
    const bindingsChanged = placements.size !== localMenus.size ||
      [...placements].some(([menu, placement]) => localMenus.get(menu) !== placement.anchor);
    if (bindingsChanged) resizeObserver?.disconnect();
    for (const menu of localMenus.keys()) {
      if (!placements.has(menu)) clearLocalMenu(menu);
    }
    for (const [menu, {anchor, offsets, minimum, type}] of placements) {
      if (bindingsChanged) {
        localMenus.set(menu, anchor);
        resizeObserver?.observe(menu);
        resizeObserver?.observe(anchor);
      }
      for (const [index, offset] of offsets.entries()) {
        setLocalProperty(menu.style, localOffsets[index], offset + 'px');
      }
      setLocalProperty(menu.style, localAnchorWidth, minimum === null ? '' : minimum + 'px');
      if (menu.getAttribute(localMarker) !== type) menu.setAttribute(localMarker, type);
    }
    return true;
  }

  async function refresh() {
    frame = 0; pending = false;
    // A submenu anchor's name also begins with --dsh-submenu-parent. Count
    // declarations of the positioning property, not values containing its name.
    const positioned = matching(targets).filter(element =>
      get.call(element.style, names['position-anchor']) || get.call(element.style, '--dsh-submenu-parent') ||
      (get.call(element.style, '--dsh-model-anchor') && element.matches('[role="menu"],[role="group"]')));
    const menus = positioned.map(menu => [menu, menuType(menu)]);
    const candidates = menus.length > 0 && menus.every(([, type]) => type);
    const backing = (!positioned.length || candidates) && matching(menuBackings)
      .find(node => getComputedStyle(node).display !== 'none');
    // A mixed set may become local again while a known portal stays open.
    // Check eligibility before resetting the shared vendor state, then measure
    // again without its generated styles. Never let both engines own a menu.
    if (last && !backing && candidates && positionLocalMenus(menus, true)) {
      cancelAnimationFrame(alignmentFrame); alignmentFrame = 0;
      dshAnchorVendor.reset();
      last = '';
      state.vendorExits++;
      state.active = false;
      state.targets = dshAnchorVendor.targets.size;
      state.observers = dshAnchorVendor.observers();
    }
    if (!last && !backing && candidates && positionLocalMenus(menus)) {
      last = '';
      return;
    }
    if (localMenus.size) {
      resizeObserver?.disconnect();
      for (const menu of localMenus.keys()) clearLocalMenu(menu);
    }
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
    let removed = false;
    for (const record of records) {
      if (record.attributeName === 'style') {
        const node = record.target;
        if (node.matches(managedStyles) && node.getRootNode() === document) bindings.add(node);
        else bindings.delete(node);
      }
      if (record.type === 'characterData') localizeFocusSheet(record.target.parentElement?.sheet);
      if (record.type !== 'childList') continue;
      localizeFocusSheet(record.target.sheet);
      for (const node of record.addedNodes) {
        localizeFocusSheet(node.sheet);
        indexBindings(node);
      }
      if (record.removedNodes.length) removed = true;
    }
    if (removed) for (const node of bindings) if (node.getRootNode() !== document) bindings.delete(node);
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
  resetBindings();
  observer.observe(document, observeOptions);
  document.addEventListener('load', event => {
    if (event.target instanceof HTMLLinkElement) {
      localizeFocusSheet(event.target.sheet);
      schedule();
    }
  }, true);
  window.addEventListener('pagehide', () => {
    observer.disconnect(); bindings.clear(); cancelAnimationFrame(frame); cancelAnimationFrame(alignmentFrame);
    resizeObserver?.disconnect();
    for (const menu of localMenus.keys()) clearLocalMenu(menu);
    generation++; dshAnchorVendor.reset(); dshAnchorVendor.clearParseCache();
    frame = 0; alignmentFrame = 0; last = undefined; state.active = false; state.targets = 0; state.observers = 0;
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted) {
      resetBindings();
      observer.observe(document, observeOptions);
      schedule();
    }
  });
  schedule();
})();
