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
  // Pinned body portals. Match their owner and DOM contract, not generated
  // CSS module class names. These mirror each owner's position-try list.
  const dialog = '[role="dialog"]';
  const picker = {selector: dialog, flipAlign: true, windowEnd: true};
  const above = {selector: dialog, side: 'top', gap: 8};
  const panels = {
    stat: above,
    context: above,
    'approval-warning': {...above, selector: dialog + material, align: 'end', wideAlign: 'end'},
    jobs: {selector: material, gap: 5},
    'font-notice': {selector: dialog, gap: 8},
    registry: {selector: 'fieldset[data-install-registry]', align: 'end', gap: 6},
    'type-filter': {selector: dialog + material},
    'schedule-catalog': {selector: 'ul', margin: 16, gap: 5, windowEnd: true},
    'schedule-date': picker,
    'schedule-clock': picker,
    'task-menu': {...picker, selector: '[role="menu"]'},
    subagents: {selector: dialog + '[data-subagent-panel]'},
  };
  const panelTypes = Object.keys(panels);
  function menuType(menu) {
    const position = anchorValue(menu, names['position-anchor']);
    for (const type of panelTypes) {
      if (position.startsWith('--dsh-' + type + '-') && menu.matches(panels[type].selector)) return type;
    }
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
      'aria-controls', 'id', 'data-match-anchor-width', 'data-submenu-layout', 'data-subagent-panel',
      'data-install-registry', 'dir', 'hidden']};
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
    '\n[' + localMarker + '="type-filter"],[' + localMarker + '="font-notice"]' +
    '{max-height:calc(100dvh - 12px - max(12px, var(--dsh-frame-overlay-top, 12px)))!important}' +
    '\n[' + localMarker + '="ordinary"][data-match-anchor-width],[' + localMarker + '="child"][data-submenu-layout="page"]' +
    '{min-width:min(var(--dsh-local-menu-anchor-width), calc(100vw - 24px))}';
  // Chromium 108 performs layout on animated SVG dash updates. Align the
  // StateDot's full rotation and two half-cycle dash transitions at 12 Hz.
  // Keep the original keyframes, synchronized start and reduced-motion rules.
  const spinner = 'svg[data-state="ongoing"][aria-hidden="true"][viewBox="0 0 24 24"][class*="spinner"]';
  alignment.textContent += `
    @media (prefers-reduced-motion: no-preference) {
      ${spinner} > g { animation-timing-function: steps(18) }
      ${spinner} > g > circle:last-child { animation-timing-function: steps(9) }
    }`;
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
      JSON.stringify(anchors.map(node => [identity(node), localMenus.has(node), node.className, node.getAttribute('role'),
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

  function localPlacement(rect, width, height, viewport, inset, options) {
    const {margin = 12, gap = 4, side = 'bottom', align = 'start', flipAlign, windowEnd,
      wideAlign = align === 'end' ? 'start' : 'end'} = options;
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
    const wide = wideAlign === 'start' ? margin : rightAligned;
    const windowY = windowEnd ? Math.max(top, bottom - height) : top;
    // Timing pickers try both sides at the preferred edge, then both at
    // the opposite trigger edge, before falling back to the window.
    if (flipAlign) {
      const opposite = align === 'end' ? start : end;
      return [[preferred, below], [preferred, above], [opposite, below], [opposite, above],
        [preferred, windowY], [rightAligned, windowY]].find(([x, y]) => fits(x, y)) ?? [rightAligned, top];
    }
    // A wide candidate still needs room on its original side. Clamping
    // above to the window top here would incorrectly prevent a flip.
    return (side === 'top' ? [above, below, windowY] : [below, above, windowY])
      .flatMap(y => [[preferred, y], [wide, y]])
      .find(([x, y]) => fits(x, y)) ?? [wide, top];
  }

  function modelPlacement(rect, width, height, viewport, inset) {
    const margin = 12, gap = 8;
    const top = Math.max(margin, inset);
    const bottom = viewport.height - margin;
    const above = Math.min(bottom, rect.top - gap) - height;
    const aligned = Math.min(viewport.width, rect.right) - width;
    return [Math.max(margin, aligned), Math.max(top, above)];
  }

  // SubagentHeaderLineage uses a fixed-width card, then tries above the
  // trigger and finally the window when the tree cannot fit on either side.
  function subagentPlacement(rect, width, height, viewport, inset) {
    const left = Math.max(16, Math.min(rect.left, viewport.width - width - 16));
    const below = rect.bottom + 5, above = rect.top - 5 - height;
    if (below >= inset && below + height <= viewport.height) return [left, below];
    if (above >= inset) return [left, above];
    return [left, Math.max(16, inset)];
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
    const current = get.call(style, key);
    if (current === value) return;
    // Chromium rounds fractional CSSOM lengths on readback. Avoid feeding
    // the same coordinates back to our style observer every animation frame.
    if (value && current.endsWith('px') && Math.abs(parseFloat(current) - parseFloat(value)) < 1 / 128) return;
    if (value === '') remove.call(style, key);
    else set.call(style, key, value);
  }

  function positionLocalMenus(menus) {
    const root = document.documentElement;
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
      if (menu.parentElement !== document.body) continue;
      const model = type === 'model', child = type === 'child';
      const key = model ? '--dsh-model-anchor' : child ? '--dsh-submenu-parent' : names['position-anchor'];
      const name = anchorValue(menu, key);
      const anchor = model ? modelAnchors.get(menu.id) : anchors.get(name);
      const {anchorSide: side, anchorAlign: align} = menu.dataset;
      if (!anchor || !anchor.getClientRects().length) continue;
      if (model && anchorValue(anchor, key) !== name) continue;
      if (type === 'ordinary' &&
          (!['top', 'bottom', 'right'].includes(side) || !['start', 'end'].includes(align))) continue;
      const style = getComputedStyle(menu);
      const contextual = menu.hasAttribute('data-context-menu') || menu.hasAttribute('data-contextual');
      const inset = contextual ? '' : get.call(style, '--dsh-frame-overlay-top').trim();
      if (style.position !== 'fixed' || style.direction !== 'ltr') continue;
      let top = 0;
      if (/^-?\d+(?:\.\d+)?px$/.test(inset)) top = parseFloat(inset);
      else if (inset) {
        // The desktop frame combines its title bar and gutter using calc().
        // Resolve absolute lengths only, leaving viewport-dependent values
        // to the vendor path that handles their full CSS geometry.
        try {top = CSSNumericValue.parse(inset).to('px').value;}
        catch {continue;}
      }
      if (!Number.isFinite(top)) continue;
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
        if (parent?.type !== 'ordinary') continue;
        const [left, topEdge] = parent.offsets;
        offsets = childPlacement({left, right: left + parent.width, top: topEdge},
          measuredWidth, viewport, top, style, layout);
      } else if (type === 'subagents') {
        offsets = subagentPlacement(rect, width, height, viewport, top);
      } else if (model) {
        offsets = modelPlacement(rect, width, height, viewport, top);
      } else {
        const options = type === 'ordinary' ? {side, align} : panels[type];
        const aligned = type === 'task-menu' && style.justifySelf === 'end' ? {...options, align: 'end'} : options;
        offsets = localPlacement(rect, measuredWidth, height, viewport, top, aligned);
      }
      placements.set(menu, {anchor, offsets, minimum, type, width: measuredWidth});
    }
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
  }

  async function refresh() {
    frame = 0; pending = false;
    // A submenu anchor's name also begins with --dsh-submenu-parent. Count
    // declarations of the positioning property, not values containing its name.
    const positioned = matching(targets).filter(element =>
      get.call(element.style, names['position-anchor']) || get.call(element.style, '--dsh-submenu-parent') ||
      (get.call(element.style, '--dsh-model-anchor') && element.matches('[role="menu"],[role="group"]')));
    const backing = matching(menuBackings).find(node => getComputedStyle(node).display !== 'none');
    // An unrelated portal must not evict already positioned panels. The
    // vendor can still use a local panel as an anchor, never as a target.
    const menus = backing || root.dataset.platform === 'darwin' ? [] :
      positioned.map(menu => [menu, menuType(menu)]).filter(([, type]) => type);
    if (menus.length || localMenus.size) positionLocalMenus(menus);
    const target = positioned.find(menu => !localMenus.has(menu)) || backing;
    // The next portal always resolves against the live styles. While the
    // previous result is inactive there is no generated positioning to update.
    if (!target && last === '') {
      if (!localMenus.size) state.idleChecksSkipped++;
      return;
    }
    const value = target ? signature() + '\n' + identity(target) : '';
    if (value === last) return;
    last = value; running = true; const turn = ++generation;
    cancelAnimationFrame(alignmentFrame); alignmentFrame = 0;
    try {
      dshAnchorVendor.reset();
      if (target) await dshAnchorVendor.apply({positionAreaContainingBlock: false, localTargets: localMenus});
      else if (state.active && localMenus.size) {
        state.vendorExits++;
        positionLocalMenus(menus);
      }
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
