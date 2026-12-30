/* Host capability adapter, loaded before the unchanged upstream application.
 * DOM: https://dom.spec.whatwg.org/#dom-abortsignal-any
 * ECMA-262: https://tc39.es/ecma262/#sec-promise.withresolvers
 * This event-based AbortSignal adapter cannot implement inaccessible native
 * abort algorithms (e.g. earlier stopImmediatePropagation listeners).
 */
(() => {
  'use strict';
  // Body/Blob bytes consumes through the original arrayBuffer operation so
  // native brand, locked/disturbed body, abort and size failures are retained.
  for (const Constructor of [globalThis.Response, globalThis.Request, globalThis.Blob]) {
    if (!Constructor || typeof Constructor.prototype.bytes === 'function') continue;
    const arrayBuffer = Constructor.prototype.arrayBuffer;
    if (typeof arrayBuffer !== 'function') continue;
    const methods = {async bytes() {return new Uint8Array(await Reflect.apply(arrayBuffer, this, []));}};
    Object.defineProperty(Constructor.prototype, 'bytes', {value: methods.bytes, writable: true, configurable: true});
  }
  // The pinned PDF bundle installs its own iterator join method, but first
  // addresses Iterator.prototype. Chromium 108 already has the intrinsic
  // iterator prototype; expose its abstract constructor without replacing
  // that shared prototype or claiming unimplemented iterator helpers.
  // https://tc39.es/ecma262/2025/multipage/control-abstraction-objects.html#sec-iterator-constructor
  if (typeof globalThis.Iterator === 'undefined') {
    const prototype = Object.getPrototypeOf(Object.getPrototypeOf([][Symbol.iterator]()));
    function Iterator() {
      if (new.target === undefined || new.target === Iterator) {
        throw new TypeError('Iterator is an abstract constructor');
      }
    }
    Object.defineProperty(Iterator, 'prototype', {value: prototype, writable: false});
    const inherited = key => ({
      configurable: true,
      get() { return key === 'constructor' ? Iterator : 'Iterator'; },
      set(value) {
        if (this === prototype) throw new TypeError('Cannot replace Iterator prototype ' + String(key));
        Object.defineProperty(this, key, {value, writable: true, enumerable: true, configurable: true});
      }
    });
    Object.defineProperty(prototype, 'constructor', inherited('constructor'));
    Object.defineProperty(prototype, Symbol.toStringTag, inherited(Symbol.toStringTag));
    Object.defineProperty(globalThis, 'Iterator', {value: Iterator, writable: true, configurable: true});
  }
  if (typeof Promise.withResolvers !== 'function') {
    const methods = {
      withResolvers() {
        let resolve, reject;
        const promise = new this((yes, no) => {
          if (resolve !== undefined || reject !== undefined) {
            throw new TypeError('Promise capability executor already invoked');
          }
          resolve = yes;
          reject = no;
        });
        if (typeof resolve !== 'function' || typeof reject !== 'function') {
          throw new TypeError('Promise capability requires callable resolvers');
        }
        return {promise, resolve, reject};
      }
    };
    Object.defineProperty(Promise, 'withResolvers', {
      value: methods.withResolvers, writable: true, configurable: true
    });
  }
  if (typeof AbortSignal.any !== 'function') {
    const aborted = Object.getOwnPropertyDescriptor(AbortSignal.prototype, 'aborted').get;
    const reason = Object.getOwnPropertyDescriptor(AbortSignal.prototype, 'reason').get;
    const add = EventTarget.prototype.addEventListener;
    const remove = EventTarget.prototype.removeEventListener;
    // The returned signal owns its controller without making source listeners
    // keep otherwise unreachable combined signals alive.
    const controllers = new WeakMap();
    const registry = new FinalizationRegistry(entries => {
      for (const [source, listener] of entries) remove.call(source, 'abort', listener);
    });
    const methods = {
      any(signals) {
        if (signals === null || (typeof signals !== 'object' && typeof signals !== 'function') ||
            typeof signals[Symbol.iterator] !== 'function') {
          throw new TypeError('AbortSignal.any requires a sequence of AbortSignals');
        }
        const sources = [];
        // Convert the entire sequence before selecting an already-aborted
        // source: a later invalid member must still throw.
        for (const source of signals) {
          aborted.call(source); // Native brand check also accepts other realms.
          sources.push(source);
        }
        const controller = new AbortController();
        for (const source of sources) {
          if (aborted.call(source)) {
            controller.abort(reason.call(source));
            return controller.signal;
          }
        }
        const weak = new WeakRef(controller);
        const entries = [];
        const cleanup = () => {
          for (const [source, listener] of entries) remove.call(source, 'abort', listener);
          entries.length = 0;
        };
        for (const source of new Set(sources)) {
          const listener = () => {
            // Ignore manually dispatched events on a non-aborted source.
            if (!aborted.call(source)) return;
            const target = weak.deref();
            cleanup();
            if (target) {
              registry.unregister(target);
              target.abort(reason.call(source));
            }
          };
          entries.push([source, listener]);
          add.call(source, 'abort', listener);
        }
        controllers.set(controller.signal, controller);
        registry.register(controller, entries, controller);
        return controller.signal;
      }
    };
    Object.defineProperty(AbortSignal, 'any', {
      value: methods.any, writable: true, configurable: true
    });
  }
})();

(() => {
if (typeof document === 'undefined' || typeof CSS === 'undefined' ||
    CSS.supports('color', 'color-mix(in srgb, red, blue)')) return;
/** Host fallback for the pinned bundled two-color sRGB expressions.
 * Original styles stay intact. Native color-mix documents and non-DOM realms
 * allocate no fallback state. The private owner reverses generated effects. */
/*__DSH_COLOR_MATH__*/
const prepared = new Map(/*__DSH_COLOR_PALETTE__*/);

const sheetCache = new WeakMap();
function stylesheetURL(link) {
  if (!link.relList.contains('stylesheet') || !link.href) return null;
  const url = new URL(link.href, document.baseURI);
  if (url.username || url.password) return null;
  if (location.protocol === 'dsh-app:') {
    return location.host === 'app' && url.protocol === 'dsh-app:' && url.host === 'app' ? url : null;
  }
  return ['http:', 'https:'].includes(location.protocol) && url.origin === location.origin ? url : null;
}
function readStylesheet(link) {
  const url = stylesheetURL(link);
  if (!url) return null;
  const cached = sheetCache.get(link);
  if (cached?.href === url.href) return cached;
  const row = {href: url.href, text: ''};
  row.ready = fetch(url.href, {redirect: 'error'}).then(async response => {
    if (!response.ok || !/^text\/css(?:;|$)/i.test(response.headers.get('content-type') ?? '')) return '';
    const css = await response.text();
    // Adjacent generated style elements resolve resource URLs against the document.
    row.text = css.replace(/url\(\s*(?:"([^"\\]*)"|'([^'\\]*)'|([^()\s"'\\]+))\s*\)/gi,
      (match, double, single, bare) => {
        const value = double ?? single ?? bare;
        if (!value || /^(?:#|[a-z][a-z0-9+.-]*:)/i.test(value)) return match;
        return 'url(' + JSON.stringify(new URL(value, url.href).href) + ')';
      });
    return row.text;
  }).catch(() => '');
  sheetCache.set(link, row);
  return row;
}
Object.defineProperty(window, Symbol.for('deepseek-win7.host.stylesheets'), {
  value: {url: stylesheetURL, read: readStylesheet}, configurable: true,
});

const escapedInlineDeclarations = String.raw`[style*="\\"]`;
const elevationInline = `[style*="--dsw-elevation-"], ${escapedInlineDeclarations}`;
const elevationParent = 'data-dsh-host-elevation-inline';
// Keep the index local to one installation. Only plain sheets can be reused:
// imports may finish loading without a mutation on the importing element.
function inspectDocumentStyles(cache, facts) {
  const rows = [], media = new Set();
  let readable = !document.adoptedStyleSheets?.length;
  for (const sheet of document.styleSheets) {
    if (sheet.media.mediaText) media.add(sheet.media.mediaText);
    let entry = cache.get(sheet);
    if (!entry) {
      facts.sheetWalks++;
      entry = {rules: [], queries: []};
      let reusable = true;
      function inspect(rules) {
        for (const rule of rules) {
          if (rule.media) entry.queries.push(rule.media);
          if (rule instanceof CSSImportRule) {
            reusable = false;
            if (rule.styleSheet) inspect(rule.styleSheet.cssRules);
            else readable = false;
          } else if (rule instanceof CSSGroupingRule) inspect(rule.cssRules);
          else if (rule instanceof CSSStyleRule) {
            const keys = [];
            for (const key of rule.style) if (key.startsWith('--')) keys.push(key);
            if (keys.length || rule.style.getPropertyValue('container-type')) entry.rules.push({rule, keys});
          } else entry.rules.push({rule});
        }
      }
      try {
        inspect(sheet.cssRules);
        if (reusable) cache.set(sheet, entry);
      } catch {readable = false;}
    } else facts.sheetHits++;
    for (const query of entry.queries) if (query.mediaText) media.add(query.mediaText);
    rows.push(entry.rules);
  }
  return {media, visit(fn) {
    for (const list of rows) for (const {rule, keys} of list) fn(rule, keys);
    return readable;
  }};
}

// At a child that inherits the stroke color, the four derived tokens compute
// to the same values as on its parent. Keep the original declarations at each
// potential rebind and retain their specificity, cascade position and values.
function scopeElevationRules(managed, externalScopes, inventory) {
  const original = 'body, body *';
  const prefix = '--dsw-elevation-';
  const derived = ['stroke', 'panel', 'prominent', 'soft'].map(name => prefix + name);
  // A [style] ancestor predicate makes Blink 108 restyle every descendant
  // when a floating preview moves. Only an actual inline elevation override
  // can require its immediate children to reset the inherited tokens.
  const sources = new Set([elevationInline, `[${elevationParent}] > *`]);
  const found = new Set();
  let supported = !externalScopes;
  const readable = inventory.visit((rule, keys) => {
    if (keys) {
      if (!keys.some(key => key.startsWith(prefix))) return;
      const {style} = rule;
      const {selectorText} = rule;
      if ((selectorText === original || selectorText === managed.get(rule)) &&
          style.length === derived.length &&
          style.getPropertyValue(derived[0]).trim() === `0 0 0 0.5px var(${prefix}stroke-color)` &&
          derived.slice(1).every(name => style.getPropertyValue(name).trim().startsWith(`var(${derived[0]}),`))) {
        found.add(rule);
      } else if (derived.some(name => style.getPropertyValue(name))) {
        // A plugin can explicitly override a derived value. Preserve the
        // original reset on every child in this case.
        supported = false;
      } else if (style.getPropertyValue(prefix + 'stroke-color')) {
        if (/::|:(?:before|after|first-letter|first-line)\b|\\/.test(selectorText) ||
            !CSS.supports(`selector(:where(${selectorText}))`)) supported = false;
        else sources.add(selectorText);
      }
    } else if (rule.cssText.includes(prefix)) supported = false;
  });
  supported &&= readable;
  for (const rule of managed.keys()) {
    if (!found.has(rule) && rule.selectorText === managed.get(rule)) rule.selectorText = original;
  }
  const selector = `body, body :where(${[...sources].join(', ')})`;
  managed.clear();
  for (const rule of found) {
    if (rule.selectorText !== (supported ? selector : original)) rule.selectorText = supported ? selector : original;
    if (supported) managed.set(rule, rule.selectorText);
  }
}

// Verify the actual, active declarations. A bundle hash or the theme
// attribute alone cannot establish the value of a locally rebound token.
function themeDefinitions(own, inventory) {
  const light = new Map(), dark = new Map(), blocked = new Set(), opaque = new Set();
  const readable = inventory.visit((rule, keys) => {
    const sheet = rule.parentStyleSheet;
    if (own.has(sheet?.ownerNode)) return;
    if (!(rule instanceof CSSStyleRule)) {
      if (rule instanceof CSSKeyframesRule || /^@property\b/.test(rule.cssText)) {
        for (const name of rule.cssText.match(/--[\w-]+/g) ?? []) {blocked.add(name); opaque.add(name);}
      }
      return;
    }
    const table = rule.selectorText === 'body' ? light :
      rule.selectorText === 'body[data-ds-dark-theme]' ? dark : null;
    for (const key of keys) {
      const value = rule.style.getPropertyValue(key).trim();
      if (value !== 'transparent') opaque.add(key);
      if (!table || rule.parentRule || sheet.ownerRule || sheet.disabled || sheet.media.mediaText ||
          rule.style.getPropertyPriority(key) || (table.has(key) && table.get(key) !== value)) blocked.add(key);
      else table.set(key, value);
    }
  });
  if (!readable) return null;
  for (const element of document.querySelectorAll('[style*="--"],' + escapedInlineDeclarations)) {
    for (const name of element.style ?? []) if (name.startsWith('--')) {
      blocked.add(name);
      opaque.add(name);
    }
  }
  function resolve(key, night, used) {
    const seen = new Set();
    while (!seen.has(key)) {
      used.add(key);
      if (blocked.has(key)) return;
      seen.add(key);
      const value = (night ? dark.get(key) : undefined) ?? light.get(key);
      const alias = /^var\((--[\w-]+)\)$/.exec(value);
      if (!alias) return value;
      key = alias[1];
    }
  }
  return {resolve, opaque};
}

function indexPaletteScopes(tokens, externalScopes, inventory) {
  if (externalScopes) return null;
  const sources = new Set([':root', escapedInlineDeclarations]);
  const dependencies = new Set(tokens), rules = [], definitions = new Map(), other = [];
  const readable = inventory.visit((rule, keys) => {
    if (!keys) {other.push(rule); return;}
    const container = Boolean(rule.style.getPropertyValue('container-type'));
    for (const name of keys) {
      let values = definitions.get(name);
      if (!values) definitions.set(name, values = []);
      values.push(rule.style.getPropertyValue(name));
    }
    if (keys.length || container) rules.push({rule, keys, container});
  });
  let cacheable = readable;
  for (const token of dependencies) for (const value of definitions.get(token) ?? []) {
    if (/[\\]|\b(?:attr|env)\(/i.test(value)) cacheable = false;
    for (const match of value.matchAll(/var\(\s*(--[a-zA-Z0-9_-]+)/g)) dependencies.add(match[1]);
  }
  const selectors = new Set();
  if (!readable) return null;
  const definesColor = key => dependencies.has(key);
  // A layout container cannot change a palette unless one of its queries
  // participates in the active color dependency graph.
  const needsContainers = rules.some(({rule, keys}) => {
    for (let parent = rule.parentRule; parent; parent = parent.parentRule) {
      if (typeof CSSContainerRule === 'undefined' || parent instanceof CSSContainerRule) return keys.some(definesColor);
    }
    return false;
  });
  if (needsContainers) sources.add('[style*="container" i]');
  for (const {rule, keys, container} of rules) {
    if (!(needsContainers && container) && !keys.some(definesColor)) continue;
    const selector = rule.selectorText;
    if (/::|:(?:before|after|first-letter|first-line)\b/.test(selector) ||
        !CSS.supports(`selector(:is(${selector}))`)) return null;
    if (/:visited\b/.test(selector)) cacheable = false;
    sources.add(selector); selectors.add(selector);
  }
  for (const rule of other) if (
    (rule instanceof CSSKeyframesRule && Array.from(rule.cssRules).some(frame => Array.from(frame.style).some(definesColor))) ||
    (/^@property\b/.test(rule.cssText) && [...dependencies].some(token => rule.cssText.includes(token)))
  ) return null;
  // For descendant/child selectors, a mutation can only affect the
  // changed subtree. Keep the general path for siblings, :has(), :empty,
  // escaped names and other selector forms we cannot bound.
  const local = [...selectors].every(selector => selector.split(',').every(part =>
    part.replace(/:not\(\.[\w-]+\)|:not\(:read-write\)|:focus-visible|:root/g, '')
      .replace(/\[[\w-]+(?:="[\w-]+")?\]/g, '').match(/^[\w.# >-]*$/)));
  const interactive = [...selectors].some(selector =>
    /:|\\/.test(selector.replace(/:not\(\.[\w-]+\)|:not\(:read-write\)|:focus-visible|:focus-within|:focus|:root/g, '')));
  const focus = [...selectors].some(selector => selector.includes(':focus'));
  const attributes = new Set();
  for (const selector of selectors) {
    for (const match of selector.matchAll(/\[([\w-]+)/g)) attributes.add(match[1]);
  }
  const scopeSelector = [...sources].join(', ');
  for (const token of dependencies) sources.add(`[style*="${token}"]`);
  return {dependencies, selector: [...sources].join(', '), scopeSelector, selectors: [...selectors],
    cacheable, local, interactive, focus, attributes};
}

let externalScopes = false;
function installColorMix() {
  if (CSS.supports('color', 'color-mix(in srgb, red, blue)')) return {active: false, dispose() {}};
  let expressions = new Map(), active = new Map(), serial = 0, pending = false;
  const originals = new Map(), own = new WeakSet(), tokens = new Set();
  const themeSheet = document.createElement('style');
  own.add(themeSheet);
  const themeKeys = new Set();
  let theme = null;
  const projectedNames = new Map();
  const loadedLinks = new WeakMap(), elevationRules = new Map();
  const elevationParents = new Set();
  const resolvedPalettes = new Map();
  const saved = new WeakMap(), mediaListeners = new Map();
  let disposed = false, pendingFrame = 0, interactionFrame = 0, watchFrame = 0;
  let stylesDirty = true;
  const sheets = new WeakMap();
  let scopeIndex = null, paletteState = null, forceRefresh = false;
  let changingElevation = false, hasAdoptedStyles = false;
  const written = new WeakMap(), properties = new WeakMap(), scopes = new Set(), errorKeys = new Set();
  const facts = {styles: 0, activeStyles: 0, styleScans: 0, sheetWalks: 0, sheetHits: 0, expressions: 0, refreshes: 0, paletteResolutions: 0,
    invalidScopes: 0, mediaScans: 0, maxRefreshMs: 0, visited: 0, indexedScopes: false,
    interactionEvents: [], cascaded: 0, styleMs: 0, indexMs: 0, preparedHits: 0, dynamicMixes: 0, scopeQueries: 0, scopeMatches: 0, fullScans: 0, computedReads: 0, tokenReads: 0,
    lastRefreshMs: 0, unchangedScopes: 0, disposed: false, errors: []};
  const containers = new Map();
  let unmeasured = 0;
  const containerObserver = typeof ResizeObserver === 'function' && new ResizeObserver(entries => {
    for (const entry of entries) {
      const container = containers.get(entry.target);
      if (!container) continue;
      const box = entry.contentBoxSize?.[0];
      // Chromium 108 supplies logical content-box sizes. Without them, keep
      // the conservative text path because writing modes can change axes.
      if (!box) continue;
      const previous = container.box;
      container.box = box;
      if (!previous) unmeasured--;
      else if (previous.inlineSize !== box.inlineSize ||
          (container.type !== 'inline-size' && previous.blockSize !== box.blockSize)) scheduleFull();
    }
  });
  function trackContainer(element, type) {
    const previous = containers.get(element);
    if (!type || type === 'normal') {
      if (previous) {
        containerObserver.unobserve(element);
        containers.delete(element);
        if (!previous.box) unmeasured--;
      }
    } else if (!previous) {
      containers.set(element, {type, box: null});
      unmeasured++;
      containerObserver.observe(element);
    } else {
      previous.type = type;
    }
  }
  function project(expression, name) {
    if (!theme) return false;
    const variants = prepared.get(expression);
    if (!variants) return false;
    const used = new Set();
    const match = night => variants.find(([inputs]) =>
      inputs.every(([key, value]) => theme.resolve(key, night, used) === value));
    const light = match(false), dark = match(true);
    for (const key of used) themeKeys.add(key);
    if (!light || !dark) return false;
    theme.light.push(name + ':' + light[1]);
    if (light[1] !== dark[1]) theme.dark.push(name + ':' + dark[1]);
    facts.preparedHits++;
    return true;
  }
  function transcribe(text) {
    let out = '', from = 0, index;
    while ((index = text.indexOf('color-mix(', from)) >= 0) {
      let end = index + 10, depth = 1;
      while (end < text.length && depth) {
        if (text[end] === '(') depth++;
        else if (text[end] === ')') depth--;
        end++;
      }
      if (depth) return text;
      let expression = text.slice(index, end);
      // Mixing an already transparent override with transparent always
      // stays transparent. Let CSS handle the override (including focus),
      // and mix just the fallback token when no override exists.
      const optional = /^color-mix\(in srgb,\s*var\((--[\w-]+),\s*(var\(--[\w-]+\))\)\s+(\d+)%\s*,\s*transparent\)$/.exec(expression);
      if (optional) themeKeys.add(optional[1]);
      const passthrough = optional && theme && Number(optional[3]) <= 100 &&
        !theme.opaque.has(optional[1]) && optional[1];
      if (passthrough) {
        themeKeys.add(passthrough);
        expression = 'color-mix(in srgb, ' + optional[2] + ' ' + optional[3] + '%, transparent)';
      }
      const dependencies = expression.match(/--[a-zA-Z0-9_-]+/g) || [];
      let replacement;
      if (!dependencies.length) {
        try {replacement = rgba(mix(expression, {}));}
        catch {}
      }
      if (replacement === undefined) {
        if (!active.has(expression)) {
          const name = expressions.get(expression) ?? projectedNames.get(expression) ?? '--dsh-host-mix-' + serial++;
          active.set(expression, name);
          if (!project(expression, name)) {
            for (const token of dependencies) tokens.add(token);
          } else theme.projected.add(expression);
        }
        replacement = 'var(' + active.get(expression) + ')';
      }
      if (passthrough) replacement = 'var(' + passthrough + ',' + replacement + ')';
      out += text.slice(from, index) + replacement;
      from = end;
    }
    return out + text.slice(from);
  }
  // Blink 108 retains var()-dependent mixes as pending substitutions in
  // inline CSS. Reuse the stylesheet palette without intercepting DOM setters.
  // Only own a complete, supported color value, never a gradient or URL.
  const inline = new Map(), inlineValues = new Map();
  const inlineSelector = '[style*="color-mix("]';
  const inlinePattern = /^color-mix\(in srgb,\s*var\(--[\w-]+\)\s*(?:\d+(?:\.\d+)?%)?\s*,\s*(?:transparent|white|black|#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})|var\(--[\w-]+\))\)$/;
  function applyInline(element, property, row) {
    const value = inlineValues.get(row.source);
    if (!value || row.applied === value) return;
    element.style.setProperty(property, value, row.priority);
    row.applied = value;
  }
  function syncInline(element, detach = false) {
    const style = element.style;
    if (!style) return;
    let props = inline.get(element);
    if (props) for (const [property, row] of props) {
      if (row.applied && style.getPropertyValue(property) === row.applied) {
        row.priority = style.getPropertyPriority(property);
        if (!detach) continue;
        style.setProperty(property, row.source, row.priority);
      }
      props.delete(property);
    }
    if (!detach && element.getAttribute('style')?.includes('color-mix(')) {
      for (const property of ['background', 'background-color', 'color', 'border-color']) {
        const source = style.getPropertyValue(property);
        if (!inlinePattern.test(source)) continue;
        const row = {source, priority: style.getPropertyPriority(property)};
        if (!props) inline.set(element, props = new Map());
        props.set(property, row);
        applyInline(element, property, row);
      }
    }
    if (props && !props.size) inline.delete(element);
  }
  const elevationCandidates = elevationInline + ',[' + elevationParent + ']';
  function syncElevationParent(element) {
    const mark = elevationRules.size > 0 && element.getRootNode() === document && element.matches(elevationInline);
    element.toggleAttribute(elevationParent, mark);
    if (mark) elevationParents.add(element);
    else elevationParents.delete(element);
  }
  function updateInline(records) {
    let changed = false, removed = false;
    for (const record of records) {
      if (record.attributeName === 'style') {
        const element = record.target;
        if (elevationRules.size && element.matches(elevationCandidates)) syncElevationParent(element);
        if (!inline.has(element) && !element.getAttribute('style')?.includes('color-mix(')) continue;
        syncInline(element, element.getRootNode() !== document);
        changed = true;
      } else if (record.type === 'childList') {
        for (const node of record.addedNodes) {
          if (node.nodeType !== Node.ELEMENT_NODE || node.getRootNode() !== document) continue;
          if (elevationRules.size) {
            if (node.matches(elevationCandidates)) syncElevationParent(node);
            if (node.childElementCount) for (const el of node.querySelectorAll(elevationCandidates)) syncElevationParent(el);
          }
          if (node.matches(inlineSelector)) {syncInline(node); changed = true;}
          if (node.childElementCount) for (const el of node.querySelectorAll(inlineSelector)) {
            syncInline(el); changed = true;
          }
        }
        if (record.removedNodes.length) removed = true;
      }
    }
    if (removed) for (const element of elevationParents) {
      if (element.getRootNode() !== document) syncElevationParent(element);
    }
    if (removed) for (const element of inline.keys()) {
      if (element.getRootNode() !== document) {syncInline(element, true); changed = true;}
    }
    if (!changed) return;
    const next = new Set();
    for (const props of inline.values()) for (const row of props.values()) next.add(row.source);
    if (next.size !== inlineValues.size || [...next].some(value => !inlineValues.has(value))) invalidateStyles();
  }
  function styles() {
    stylesDirty = false; facts.styleScans++;
    const started = performance.now();
    facts.inlineElements = inline.size;
    themeKeys.clear();
    theme = !externalScopes && themeDefinitions(own, inspectDocumentStyles(sheets, facts));
    if (theme) Object.assign(theme, {light: [], dark: [], projected: new Set()});
    resolvedPalettes.clear();
    active = new Map(); tokens.clear();
    function source(original) {
      if (original.tagName !== 'LINK') return original.textContent;
      const row = readStylesheet(original);
      if (row && loadedLinks.get(original) !== row) {
        loadedLinks.set(original, row);
        row.ready.then(invalidateStyles);
      }
      return row?.text ?? '';
    }
    for (const [original, clone] of originals) {
      if (!original.isConnected || !source(original).includes('color-mix(')) {
        clone.remove(); originals.delete(original);
      }
    }
    for (const original of document.querySelectorAll('style,link[rel~="stylesheet"]')) {
      if (own.has(original)) continue;
      const text = source(original);
      if (!text.includes('color-mix(')) continue;
      const transformed = transcribe(text);
      let clone = originals.get(original);
      if (!clone) {
        clone = document.createElement('style'); own.add(clone);
        clone.setAttribute('data-dsh-color-mix-fallback', '');
        originals.set(original, clone); facts.styles++;
      }
      for (const attribute of ['media', 'type', 'title']) {
        const value = original.getAttribute(attribute);
        if (value === null) clone.removeAttribute(attribute);
        else if (clone.getAttribute(attribute) !== value) clone.setAttribute(attribute, value);
      }
      if (clone.nonce !== original.nonce) clone.nonce = original.nonce;
      if (clone.textContent !== transformed) clone.textContent = transformed;
      if (original.nextSibling !== clone) original.after(clone);
      const disabled = Boolean(original.disabled || original.sheet?.disabled);
      if (clone.sheet && clone.sheet.disabled !== disabled) clone.sheet.disabled = disabled;
    }
    inlineValues.clear();
    for (const [element, props] of inline) for (const [property, row] of props) {
      if (!inlineValues.has(row.source)) inlineValues.set(row.source, transcribe(row.source));
      applyInline(element, property, row);
    }
    projectedNames.clear();
    facts.cascaded = theme ? theme.projected.size : 0;
    if (facts.cascaded) {
      const css = 'body{' + theme.light.join(';') + '}body[data-ds-dark-theme]{' + theme.dark.join(';') + '}';
      if (themeSheet.textContent !== css) themeSheet.textContent = css;
      if (!themeSheet.isConnected) document.head.append(themeSheet);
      for (const expression of theme.projected) {
        projectedNames.set(expression, active.get(expression));
        active.delete(expression);
      }
    } else themeSheet.remove();
    theme = null;
    expressions = active;
    const indexed = performance.now();
    facts.styleMs += indexed - started;
    facts.expressions = expressions.size; facts.activeStyles = originals.size;
    // Include the new clones, reusing the original sheets inspected above.
    const inventory = inspectDocumentStyles(sheets, facts);
    syncMedia(inventory.media);
    const hadElevation = elevationRules.size > 0;
    changingElevation = true;
    try {scopeElevationRules(elevationRules, externalScopes, inventory);}
    finally {changingElevation = false;}
    if (!hadElevation && elevationRules.size) {
      for (const el of document.querySelectorAll(elevationCandidates)) syncElevationParent(el);
    } else if (!elevationRules.size) {
      for (const el of elevationParents) syncElevationParent(el);
    }
    scopeIndex = expressions.size ? indexPaletteScopes(tokens, externalScopes, inventory) : null;
    paletteState = null;
    facts.indexedScopes = scopeIndex !== null;
    facts.indexMs += performance.now() - indexed;
    observeChanges();
  }
  function release(element, name) {
    const values = saved.get(element), previous = values?.get(name);
    if (previous) {
      if (previous.value) element.style.setProperty(name, previous.value, previous.priority);
      else element.style.removeProperty(name);
      values.delete(name);
    }
  }
  function claim(element, name, color) {
    let values = saved.get(element);
    if (!values) {values = new Map(); saved.set(element, values);}
    if (!values.has(name)) values.set(name, {value: element.style.getPropertyValue(name), priority: element.style.getPropertyPriority(name)});
    if (element.style.getPropertyValue(name) !== color) element.style.setProperty(name, color);
  }
  function clear(element) {
    for (const name of properties.get(element) ?? []) release(element, name);
    properties.delete(element); scopes.delete(element);
  }
  function paletteFingerprint(elements) {
    if (!scopeIndex?.cacheable || document.querySelector(escapedInlineDeclarations)) return null;
    const state = new Map();
    const {selectors, dependencies} = scopeIndex;
    for (const element of elements) {
      let parent = element.parentElement;
      while (parent && !state.has(parent)) parent = parent.parentElement;
      let signature = '';
      for (const selector of selectors) signature += element.matches(selector) ? '1' : '0';
      for (const name of element.style ?? []) {
        if (!dependencies.has(name) && name !== 'container' && name !== 'container-type' && name !== 'container-name') continue;
        const value = element.style.getPropertyValue(name);
        // An arbitrary inline alias can introduce an unindexed dependency.
        if (/var\(|env\(|attr\(/i.test(value)) return null;
        signature += JSON.stringify([name, value, element.style.getPropertyPriority(name)]);
      }
      state.set(element, {parent, signature});
    }
    return state;
  }
  function refresh() {
    pending = false; pendingFrame = 0;
    if (disposed) return;
    const mustRead = forceRefresh;
    forceRefresh = false;
    const started = performance.now();
    facts.visited = 0;
    try {refreshScopes(mustRead);}
    finally {
      syncInteractions();
      facts.lastRefreshMs = performance.now() - started;
      facts.maxRefreshMs = Math.max(facts.maxRefreshMs, facts.lastRefreshMs);
    }
  }
  function refreshScopes(mustRead) {
    const adopted = Boolean(document.adoptedStyleSheets?.length);
    if (adopted !== hasAdoptedStyles) {
      hasAdoptedStyles = adopted;
      stylesDirty = true;
    }
    if (stylesDirty) styles();
    facts.refreshes++;
    if (!expressions.size) {
      for (const element of [...scopes]) clear(element);
      if (containerObserver) containerObserver.disconnect();
      containers.clear(); unmeasured = 0;
      return;
    }
    for (const element of scopes) if (!element.isConnected) clear(element);
    for (const element of containers.keys()) if (!element.isConnected) trackContainer(element, 'normal');
    const elements = document.querySelectorAll(scopeIndex?.selector ?? '*');
    facts.scopeQueries++;
    facts.scopeMatches += elements.length;
    if (!scopeIndex) facts.fullScans++;
    const state = paletteFingerprint(elements), previousState = paletteState;
    paletteState = state;
    if (!mustRead && state && previousState?.size === state.size &&
        [...state].every(([element, row]) => {
          const previous = previousState.get(element);
          return previous?.parent === row.parent && previous.signature === row.signature;
        })) {facts.unchangedScopes++; return;}
    const elementPalettes = new Map(), palettes = new Map();
    const tokenNames = [...tokens];
    const values = new Array(tokenNames.length);
    const snapshots = [];
    // CSS custom properties inherit their computed value. Walk only possible
    // declarations and query containers in normal DOM order, then use the
    // closest indexed ancestor as the parent palette through unindexed nodes.
    // Keep all style reads ahead of writes to avoid repeated recalculation.
    for (const element of elements) {
      facts.visited++;
      if (!element.style || element.tagName === 'STYLE' || element.tagName === 'SCRIPT') continue;
      facts.computedReads++;
      facts.tokenReads += tokenNames.length;
      const computed = getComputedStyle(element);
      if (containerObserver) trackContainer(element, computed.containerType);
      let parent = element.parentElement;
      while (parent && !elementPalettes.has(parent)) parent = parent.parentElement;
      const parentPalette = elementPalettes.get(parent);
      let inherited = parentPalette !== undefined;
      for (let index = 0; index < tokenNames.length; index++) {
        const value = computed.getPropertyValue(tokenNames[index]).trim();
        values[index] = value;
        if (inherited && value !== parentPalette.values[index]) inherited = false;
      }
      const previous = properties.get(element);
      if (inherited) {
        elementPalettes.set(element, parentPalette);
        // Only previously owned properties need work when the parent now supplies the palette.
        if (previous) snapshots.push({element, previous});
        continue;
      }
      const signature = JSON.stringify(values);
      let palette = palettes.get(signature);
      if (!palette) {
        palette = {signature, values: values.slice(), colors: resolvedPalettes.get(signature)};
        palettes.set(signature, palette);
      }
      elementPalettes.set(element, palette);
      snapshots.push({element, previous, palette, parentPalette});
    }
    for (const element of containers.keys()) {
      if (!elementPalettes.has(element)) trackContainer(element, 'normal');
    }
    for (const element of scopes) {
      if (elementPalettes.has(element)) continue;
      clear(element);
      written.set(element, element.getAttribute('style'));
    }
    for (const {element, previous, palette, parentPalette} of snapshots) {
      if (!palette) {
        clear(element);
        written.set(element, element.getAttribute('style'));
        continue;
      }
      if (!palette.colors) {
        facts.paletteResolutions++;
        const variables = Object.fromEntries(tokenNames.map((token, index) => [token, palette.values[index]]));
        palette.colors = new Map();
        for (const [expression, name] of expressions) {
          // Never select by theme name alone. Plugins can rebind any token
          // locally. Match the exact expression and all computed inputs.
          const match = prepared.get(expression)?.find(([inputs]) =>
            inputs.every(([key, value]) => variables[key] === value));
          if (match) {
            facts.preparedHits++;
            palette.colors.set(name, match[1]);
            continue;
          }
          facts.dynamicMixes++;
          try {palette.colors.set(name, rgba(mix(expression, variables)));}
          catch (error) {
            palette.colors.set(name, null);
            if (error.cssInvalid) {facts.invalidScopes++; continue;}
            const key = expression + ':' + error.message;
            if (!errorKeys.has(key)) {
              errorKeys.add(key);
              if (facts.errors.length < 64) facts.errors.push({expression, message: error.message});
            }
          }
        }
        // Only color strings and failure markers survive the frame. Animated
        // palettes and temporary plugins must not grow the cache indefinitely.
        if (resolvedPalettes.size >= 64) resolvedPalettes.delete(resolvedPalettes.keys().next().value);
        resolvedPalettes.set(palette.signature, palette.colors);
      }
      // Generated values inherit in CSS. An element only needs declarations
      // for colors that actually differ from the parent's resolved palette.
      let needed;
      for (const [name, color] of palette.colors) {
        if (parentPalette?.colors.get(name) === color) continue;
        (needed ??= new Set()).add(name);
        claim(element, name, color ?? 'initial');
      }
      if (previous) for (const name of previous) if (!needed?.has(name)) release(element, name);
      if (needed) {
        properties.set(element, needed);
        scopes.add(element);
      } else {
        properties.delete(element);
        scopes.delete(element);
      }
      written.set(element, element.getAttribute('style'));
    }
  }
  function schedule() {
    if (disposed || pending) return;
    cancelAnimationFrame(interactionFrame); interactionFrame = 0;
    pending = true; pendingFrame = requestAnimationFrame(refresh);
  }
  function scheduleFull() {forceRefresh = true; schedule();}
  function scheduleMenuRefresh() {
    if (disposed || pending || interactionFrame || !expressions.size) return;
    // Let the menu paint with its inherited palette. Resolve any local
    // overrides after that first frame, without extending the wait on hover.
    interactionFrame = requestAnimationFrame(() => {
      interactionFrame = requestAnimationFrame(refreshMenuColors);
    });
  }
  function refreshMenuColors() {
    interactionFrame = 0;
    refresh();
  }
  function invalidateStyles() {stylesDirty = true; schedule();}
  function syncMedia(queries) {
    facts.mediaScans++;
    queries.add('(prefers-color-scheme: dark)');
    queries.add('(forced-colors: active)');
    for (const [query, media] of mediaListeners) if (!queries.has(query)) {media.removeEventListener('change', scheduleFull); mediaListeners.delete(query);}
    for (const query of queries) if (!mediaListeners.has(query)) {const media = matchMedia(query); media.addEventListener('change', scheduleFull); mediaListeners.set(query, media);}
  }
  function watchDisabled() {
    if (disposed) return;
    for (const [original, clone] of originals) if (clone.sheet) {
      const disabled = Boolean(original.disabled || original.sheet?.disabled);
      if (clone.sheet.disabled !== disabled) {clone.sheet.disabled = disabled; schedule();}
    }
    watchFrame = requestAnimationFrame(watchDisabled);
  }
  const sheetPrototype = StyleSheet.prototype;
  const disabledProperty = Object.getOwnPropertyDescriptor(sheetPrototype, 'disabled');
  const restoreRuleMethods = [];
  function observeCSSOM(owner, name, member, changed) {
    if (!owner) return;
    const descriptor = Object.getOwnPropertyDescriptor(owner, name);
    if (!descriptor?.configurable || typeof descriptor[member] !== 'function') return;
    const original = descriptor[member];
    const wrapped = function (...args) {
      const result = Reflect.apply(original, this, args);
      if (!disposed) changed(this, args);
      return result;
    };
    Object.defineProperty(owner, name, {...descriptor, [member]: wrapped});
    restoreRuleMethods.push(() => {
      if (Object.getOwnPropertyDescriptor(owner, name)?.[member] === wrapped) Object.defineProperty(owner, name, descriptor);
    });
  }
  function changedRule(rule) {
    while (rule?.parentRule) rule = rule.parentRule;
    const owner = rule?.parentStyleSheet?.ownerNode;
    if (owner?.ownerDocument === document && owner.isConnected && !own.has(owner)) invalidateStyles();
  }
  for (const prototype of [CSSStyleSheet.prototype, window.CSSGroupingRule?.prototype]) {
    for (const name of ['insertRule', 'deleteRule', 'addRule', 'removeRule']) {
      observeCSSOM(prototype, name, 'value', target => {
        const sheet = target.parentStyleSheet || target;
        sheets.delete(sheet);
        const owner = sheet.ownerNode;
        if (owner?.ownerDocument === document && owner.isConnected && !own.has(owner)) invalidateStyles();
      });
    }
  }
  observeCSSOM(CSSStyleRule.prototype, 'selectorText', 'set', rule => {
    if (!changingElevation) changedRule(rule);
  });
  for (const name of ['setProperty', 'removeProperty', 'cssText']) {
    observeCSSOM(CSSStyleDeclaration.prototype, name, name === 'cssText' ? 'set' : 'value', (style, [text]) => {
      if (!style.parentRule) return;
      sheets.delete(style.parentRule.parentStyleSheet);
      if (name === 'cssText' || themeKeys.has(text) || tokens.has(text) || scopeIndex?.dependencies.has(text) ||
          text === 'container' || text === 'container-type' || text === 'container-name' ||
          typeof text === 'string' && text.startsWith('--dsw-elevation-')) {
        changedRule(style.parentRule);
      }
    });
  }
  function requireOriginalScopes() {
    if (externalScopes) return;
    externalScopes = true;
    invalidateStyles();
  }
  observeCSSOM(Element.prototype, 'attachShadow', 'value', requireOriginalScopes);
  observeCSSOM(CSS, 'registerProperty', 'value', (_, [definition]) => {
    // The anchor adapter registers randomized, non-inheriting geometry
    // variables on first use. Plugin properties can still affect colors.
    if (typeof dshAnchorVendor !== 'undefined' && dshAnchorVendor.ownsRegistration(definition)) return;
    requireOriginalScopes();
  });
  observeCSSOM(Document.prototype, 'adoptedStyleSheets', 'set', invalidateStyles);
  function setDisabled(value) {
    const before = disabledProperty.get.call(this);
    disabledProperty.set.call(this, value);
    const node = this.ownerNode;
    if (node?.ownerDocument === document && node.isConnected && !own.has(node) &&
        before !== disabledProperty.get.call(this)) invalidateStyles();
  }
  if (disabledProperty?.configurable && disabledProperty.set) {
    Object.defineProperty(sheetPrototype, 'disabled', {...disabledProperty, set: setDisabled});
  } else {
    watchFrame = requestAnimationFrame(watchDisabled);
  }
  const stylesheetNodes = 'style,link[rel~="stylesheet"],base';
  // Shared MenuSurface markup, including the model picker.
  const menuSurfaces = '[data-menu-material="translucent"],[data-menu-backing][aria-hidden="true"][style*="--dsh-menu-anchor"]';
  const menuTriggers = '[aria-haspopup="menu"]';
  function isMenuMutation(record) {
    if (record.type === 'attributes' && !['class', 'style'].includes(record.attributeName)) return false;
    const element = record.target.nodeType === Node.ELEMENT_NODE ? record.target : record.target.parentElement;
    if (element?.closest(menuSurfaces)) return true;
    if (record.type !== 'childList' || record.target !== document.body) return false;
    const changed = [...record.addedNodes, ...record.removedNodes];
    return changed.length > 0 && changed.every(node => node.matches?.(menuSurfaces));
  }
  function onInteraction(event) {
    if (!expressions.size) return;
    if (event.target.closest?.(menuSurfaces + ',' + menuTriggers)) scheduleMenuRefresh();
    else schedule();
  }
  // Shiki emits thousands of color:var(--shiki-...) spans per large diff.
  // A reference cannot rebind a token. Keep escapes and comments on the
  // conservative path, including comments between a name and its colon.
  function mayDeclare(element) {
    const text = element.getAttribute('style');
    return text && /(?:^|[;}])\s*--|\\|\/\*/.test(text);
  }
  function containsScope(node) {
    if (!node.childElementCount) return false;
    if (node.querySelector(scopeIndex.scopeSelector)) return true;
    for (const child of node.querySelectorAll('[style*="--"]')) {
      if (mayDeclare(child) && child.matches(scopeIndex.selector)) return true;
    }
    return false;
  }
  function touchesPalette(record) {
    if (!expressions.size) return false;
    if (!paletteState || !scopeIndex?.local || unmeasured) return true;
    if (record.type === 'attributes') {
      const node = record.target;
      if (paletteState.has(node) || node.matches(scopeIndex.selector)) return true;
      if (record.attributeName === 'style' && !scopeIndex.attributes.has('style')) return false;
      if (!node.childElementCount) return false;
      for (const element of paletteState.keys()) if (node.contains(element)) return true;
      return containsScope(node);
    }
    if (record.type !== 'childList') return false;
    for (const node of record.removedNodes) {
      if (node.nodeType !== Node.ELEMENT_NODE) continue;
      for (const element of paletteState.keys()) if (node.contains(element)) return true;
    }
    for (const node of record.addedNodes) {
      if (node.nodeType === Node.ELEMENT_NODE &&
          (node.matches(scopeIndex.selector) || containsScope(node))) return true;
    }
    return false;
  }
  // Recheck the static proof if an inline declaration changes the cascade.
  // Track removal as well so an unloaded plugin can return to native CSS.
  function declaresThemeKey(element) {
    if (!mayDeclare(element)) return false;
    for (const key of element.style ?? []) if (themeKeys.has(key)) return true;
    return false;
  }
  function changesTheme(record) {
    if (record.type === 'attributes' && record.attributeName === 'style') {
      const previous = record.oldValue ?? '', next = record.target.getAttribute('style') ?? '';
      if (previous === next || written.get(record.target) === next) return false;
      if (!previous.includes('--') && !next.includes('--') && !previous.includes('\\') && !next.includes('\\')) return false;
      if (previous.includes('\\') || next.includes('\\') || previous.includes('/*') || next.includes('/*')) return true;
      return (previous + ';' + next).match(/--[\w-]+(?=\s*:)/g)?.some(key => themeKeys.has(key));
    }
    if (record.type !== 'childList') return false;
    const selector = '[style*="--"],' + escapedInlineDeclarations;
    for (const node of [...record.addedNodes, ...record.removedNodes]) {
      if (node.nodeType !== Node.ELEMENT_NODE) continue;
      if (declaresThemeKey(node)) return true;
      for (const el of node.querySelectorAll(selector)) if (declaresThemeKey(el)) return true;
    }
    return false;
  }
  const observer = new MutationObserver(records => {
    updateInline(records);
    facts.inlineElements = inline.size;
    if (themeKeys.size && records.some(changesTheme)) invalidateStyles();
    if (records.some(record => !own.has(record.target) && (
        record.target.matches?.('style,link,base') ||
        (record.type === 'characterData' && !own.has(record.target.parentElement) &&
          record.target.parentElement?.tagName === 'STYLE') ||
        (record.type === 'childList' && [...record.addedNodes, ...record.removedNodes].some(node => !own.has(node) &&
          (node.nodeType === 1 && (node.matches(stylesheetNodes) || node.querySelector(stylesheetNodes)))))))) invalidateStyles();
    let menuChanged = false;
    for (const record of records) {
      if (own.has(record.target) || own.has(record.target.parentElement)) continue;
      if (record.type === 'characterData' && containerObserver && !unmeasured &&
          record.target.nodeType === Node.TEXT_NODE && record.oldValue && record.target.data) {
        const parent = record.target.parentElement;
        // Nonempty text cannot change :empty. Text still participates in
        // directionality and in the values of some form controls.
        if (parent?.namespaceURI === 'http://www.w3.org/1999/xhtml' &&
            !parent.closest('style,textarea,option,bdi,[dir="auto" i]')) continue;
      }
      if (record.type === 'attributes' && record.attributeName === 'style' && written.get(record.target) === record.target.getAttribute('style')) continue;
      if (record.type === 'childList' && [...record.addedNodes, ...record.removedNodes].every(node => own.has(node))) continue;
      if (!touchesPalette(record)) continue;
      if (!isMenuMutation(record)) {schedule(); return;}
      menuChanged = true;
    }
    if (menuChanged) scheduleMenuRefresh();
  });
  function observeChanges() {
    const attributeFilter = new Set(['class', 'style', 'id', 'dir', 'href', 'rel', 'media', 'type', 'title',
      'nonce', 'disabled', 'data-theme', 'data-dsw-theme', 'data-ds-dark-theme']);
    for (const name of scopeIndex?.attributes ?? []) attributeFilter.add(name);
    observer.observe(document, {subtree: true, childList: true, characterData: true, characterDataOldValue: true, attributeOldValue: true,
      attributes: true, attributeFilter: [...attributeFilter]});
  }
  for (const element of document.querySelectorAll(inlineSelector)) syncInline(element);
  observeChanges();
  const focusEvents = ['focusin', 'focusout'];
  const allEvents = ['pointerover', 'pointerout', ...focusEvents];
  const noEvents = [];
  function syncInteractions() {
    // Unknown providers and untracked inline dependencies need conservative
    // invalidation. Static theme declarations need no document listeners.
    const events = !expressions.size ? noEvents :
      !paletteState || scopeIndex.interactive ? allEvents :
      scopeIndex.focus ? focusEvents : noEvents;
    if (facts.interactionEvents === events) return;
    for (const event of facts.interactionEvents) document.removeEventListener(event, onInteraction, true);
    for (const event of events) document.addEventListener(event, onInteraction, true);
    facts.interactionEvents = events;
  }
  window.addEventListener('resize', scheduleFull);
  for (const event of ['beforeprint', 'afterprint']) window.addEventListener(event, scheduleFull);
  function dispose() {
    if (disposed) return;
    disposed = true; facts.disposed = true;
    observer.disconnect(); cancelAnimationFrame(pendingFrame); cancelAnimationFrame(interactionFrame); cancelAnimationFrame(watchFrame);
    if (containerObserver) containerObserver.disconnect();
    containers.clear();
    if (Object.getOwnPropertyDescriptor(sheetPrototype, 'disabled')?.set === setDisabled) {
      Object.defineProperty(sheetPrototype, 'disabled', disabledProperty);
    }
    for (const restore of restoreRuleMethods) restore();
    for (const event of facts.interactionEvents) document.removeEventListener(event, onInteraction, true);
    facts.interactionEvents = noEvents;
    window.removeEventListener('resize', scheduleFull);
    for (const event of ['beforeprint', 'afterprint']) window.removeEventListener(event, scheduleFull);
    for (const media of mediaListeners.values()) media.removeEventListener('change', scheduleFull);
    mediaListeners.clear();
    for (const [rule, selector] of elevationRules) if (rule.selectorText === selector) rule.selectorText = 'body, body *';
    elevationRules.clear();
    for (const el of elevationParents) syncElevationParent(el);
    for (const element of inline.keys()) syncInline(element, true);
    inlineValues.clear(); facts.inlineElements = 0;
    themeSheet.remove(); themeKeys.clear();
    for (const clone of originals.values()) clone.remove(); originals.clear();
    for (const element of [...scopes]) clear(element);
    expressions.clear(); active.clear(); tokens.clear(); resolvedPalettes.clear();
    facts.activeStyles = facts.expressions = 0;
  }
  schedule();
  return {active: true, facts, dispose, fallbackFor(original) {return originals.get(original);}};
}
const key = Symbol.for('deepseek-win7.host.color-mix');
window[key]?.dispose();
let current, listening = false;
function hidden() {current?.dispose();}
function shown(event) {if (event.persisted) manager.install();}
const manager = {install() {
    current?.dispose(); current = installColorMix();
    Object.defineProperty(window, key, {value: manager, configurable: true});
    if (!listening) {window.addEventListener('pagehide', hidden); window.addEventListener('pageshow', shown); listening = true;}
    return current;
  }, dispose() {
    current?.dispose(); window.removeEventListener('pagehide', hidden); window.removeEventListener('pageshow', shown); listening = false;
    if (window[key] === manager) delete window[key];
  }, get current() {return current;}};
manager.install();

})();

(() => {
  if (typeof document === 'undefined' || CSS.supports('anchor-name: --dsh-native')) return;
  const overlay = 'data-conversation-composer-overlay';
  const following = 'data-chat-following-tail';
  // Mirror three stable conversation states so old Blink does not walk
  // the editor and transcript subtrees to invalidate ancestor :has() rules.
  const predicates = [
    {pattern: /(\.[\w-]+):has\(\[data-conversation-composer-overlay\]\)/g,
      attribute: 'data-dsh-host-composer-overlay', source: `[${overlay}]`},
    {pattern: /(\[data-conversation-scroll\]):has\((\.[\w-]+)\)/g,
      property: 'overscroll-behavior-y', attribute: 'data-dsh-host-chat-scroll'},
    {pattern: /(\[data-conversation-scroll\]):has\((\.[\w-]+\[data-chat-following-tail\])\)/g,
      property: 'overflow-anchor', attribute: 'data-dsh-host-chat-tail', source: `[${following}]`, double: true},
  ];
  // Keep independent markers for unrelated :has() arguments, including
  // rules loaded later by plugins. Drop their ownership with the stylesheet.
  const localized = new Map();
  const bindings = new Set();
  let bindingSelector = '';
  // Blink 108 invalidates sibling rows on every Markdown insertion under
  // :has(). These three predicates depend only on the first two child levels.
  const slot = '[data-slot="conversation.chat.node"]';
  const batch = 'data-chat-steering-batch';
  const slotStates = [
    [':has(> ' + slot + ':empty)', 'data-dsh-host-slot-empty', child => child.matches(':empty')],
    [':has(> ' + slot + ' > [' + batch + '])', 'data-dsh-host-slot-batch',
      child => Array.from(child.children).some(item => item.hasAttribute(batch))],
    [':has(> ' + slot + ' > [' + batch + '="start"])', 'data-dsh-host-slot-start',
      child => Array.from(child.children).some(item => item.getAttribute(batch) === 'start')],
  ];
  const rowSelector = slotStates.map(([, attribute]) => '[' + attribute + ']').join(',');
  const markedRows = new Set();
  const slotRules = new Set();
  // ConversationWidthControls publishes the column width on every frame of
  // a sidebar slide. Blink 108 inherits the changing token through the whole
  // transcript even while clamp() returns the same width. Only substitute
  // equivalent inputs in the pinned body rule, leaving the root measurement,
  // proportional range and user preference intact.
  const bound = 'data-dsh-host-column-bound';
  const columnRules = new Map();
  const bounded = new Set();
  function syncColumn(root) {
    const width = root.hasAttribute('data-phase') && root.getRootNode() === document &&
      root.style.getPropertyValue('--dsh-conversation-column-width').trim().match(/^(\d+)px$/);
    const size = width && Number(width[1]) * 0.64;
    const next = width && (size <= 680 ? 'min' : size >= 920 ? 'max' : '');
    if (next) {
      if (root.getAttribute(bound) !== next) root.setAttribute(bound, next);
      bounded.add(root);
    } else if (bounded.delete(root)) root.removeAttribute(bound);
  }
  const columns = new MutationObserver(records => {
    for (const {target} of records) {
      if (target.hasAttribute('data-phase') || bounded.has(target)) syncColumn(target);
    }
  });
  function localizeColumn(rule, original, sheet) {
    if (!/^\.[\w-]+_body$/.test(original) ||
        rule.style.getPropertyValue('--dsh-chat-content-width').replace(/\s/g, '').replace('*0.64', '*.64') !==
        'var(--dsh-chat-user-width,clamp(680px,calc(var(--dsh-conversation-column-width,0px)*.64),920px))') return;
    const style = document.createElement('style');
    const body = original + '[data-conversation-content][data-conversation-region="chat"]';
    style.textContent = `
      [${bound}="min"] > ${body} {--dsh-conversation-column-width: 0px}
      [${bound}="max"] > ${body} {--dsh-conversation-column-width: 1437.5px}`;
    document.head.append(style);
    if (!columnRules.size) {
      for (const root of document.querySelectorAll('[data-phase][style]')) syncColumn(root);
      columns.observe(document, {subtree: true, attributes: true, attributeFilter: ['style', 'data-phase']});
    }
    columnRules.set(rule, style);
    localized.set(rule, {original, sheet, owned: []});
  }
  // In Blink 108 an insertion at the end of the flow invalidates even the
  // folded history for A ~ A and A + B. Keep the original right-hand tests
  // and specificity. For A ~ A only the first matching child is exceptional.
  const peer = 'data-dsh-host-gap-peer';
  const containers = new Map();
  const markedParents = new Map();
  const gapTests = new Map();
  let peerParents = '', peersDirty = false;
  function narrowPeers(rule, original, plugin) {
    if (!original.includes(' + ') && !original.includes(' ~ ')) return original;
    if (plugin === '@deepseek-ai/dsh-client-ui-workspace' &&
        /^\.[\w-]+_flatList > \* \+ \*, .*_groupSection > \* \+ \*$/.test(original)) {
      return original.replaceAll(' > * + *', ' > :where(:not(:first-child))');
    }
    const conditions = [];
    let next = original;
    const token = name => '[' + peer + '~="' + name + '"]';
    const first = (scope, test) => {
      const pair = scope + ' > ' + test + ' ~ ' + test;
      if (original !== pair && !original.startsWith(pair + ', ')) return;
      // Repeat the predicate in :is() to retain its specificity twice.
      conditions.push({scope, test, name: 'first'});
      next = next.replace(pair, scope + ' > ' + test + ':is(' + test + '):where(:not(' + token('first') + '))');
    };
    const after = (scope, test, name, weight) => {
      const pair = scope + ' > ' + test + ' + ';
      if (!original.includes(pair)) return;
      conditions.push({scope, test, name});
      next = next.replaceAll(pair, scope + ' > ' + token(name).repeat(weight));
    };
    const details = /^(\.[\w-]+_details) > div \+ div$/.exec(original);
    if (plugin === '@deepseek-ai/dsh-client-ui-user-questions' && details && rule.style.marginTop === '12px') {
      conditions.push({scope: details[1], test: 'div', name: 'div'});
      next = details[1] + ' > div:is(div):where(' + token('div') + ')';
    }
    if (plugin === '@deepseek-ai/dsh-client-ui-chat') {
      // RunningStatus shares the flow parent with every past turn. Even one
      // matching + .running rule enables sibling invalidation for that list.
      const prefix = original.match(/(\.[\w-]+)_running\b/)?.[1];
      if (prefix) {
        const running = prefix + '_running';
        const column = prefix + '_column';
        const item = prefix + '_flowItem';
        const flowSlot = '[data-slot="conversation.chat.flow"]';
        const scope = ':is(' + column + ', ' + flowSlot + ')';
        const tail = item + '[data-chat-flow-kind="turn-tail"]';
        const steering = item + '[data-chat-flow-kind="steering"]';
        if (original === tail + ' + ' + running) {
          conditions.push({scope, test: tail, name: 'tail'});
          next = running + token('tail').repeat(2);
        } else if (original === ':where(' + column + ' > ' + flowSlot + ' > ' + steering + ') + ' + running) {
          conditions.push({scope, test: steering, name: 'steering'});
          next = ':where(' + column + ' > ' + flowSlot + ') > ' + running + ':where(' + token('steering') + ')';
        } else if (original === running + ' + [data-pending-steering]') {
          conditions.push({scope, test: running, name: 'running'});
          next = token('running') + '[data-pending-steering]';
        }
      }
    }
    if (plugin === '@deepseek-ai/dsh-client-ui-chat' && rule.cssText.includes('--dsh-chat-flow-gap')) {
      const group = /^(\.[\w-]+_content) > /.exec(original);
      if (group) first(group[1], ':not([hidden]):not(:empty)');
      const flow = original.match(/:is\(\.[\w-]+_column, \[data-slot="conversation\.chat\.flow"\]\)/)?.[0];
      if (flow) {
        const names = original.match(/:not\((\.[\w-]+_textInteraction)\):not\((\.[\w-]+_flowItem):is\(/);
        if (names) first(flow, ':not([hidden]):not(' + names[1] + '):not(' + names[2] + ':is(:empty, ' + slotStates[0][0] + '))');
        after(flow, '[data-chat-group-part="response"]:not([hidden]):not(:empty)', 'answer', 3);
        const process = '[data-chat-flow-kind="turn-process"]';
        after(flow, process + ':not(:empty, ' + slotStates[0][0] + ')', 'filled', 3);
        after(flow, process, 'process', 1);
      }
    }
    if (conditions.length) {containers.set(rule, conditions); peersDirty = true;}
    return next;
  }
  function syncPeers(parents) {
    const stale = new Set(), next = new Map();
    for (const parent of parents) {
      for (const el of markedParents.get(parent) ?? []) stale.add(el);
      markedParents.delete(parent);
      if (!peerParents || parent.getRootNode() !== document || !parent.matches(peerParents)) continue;
      const marked = new Set();
      for (const [scope, tests] of gapTests) {
        if (!parent.matches(scope)) continue;
        for (const [test, name] of tests) {
          for (let el = parent.firstElementChild; el; el = el.nextElementSibling) {
            if (!el.matches(test)) continue;
            const target = name === 'first' ? el : el.nextElementSibling;
            if (!target) break;
            marked.add(target);
            if (!next.has(target)) next.set(target, new Set());
            next.get(target).add(name);
            if (name === 'first') break;
          }
        }
      }
      if (marked.size) markedParents.set(parent, marked);
    }
    for (const el of stale) if (!next.has(el)) el.removeAttribute(peer);
    for (const [el, names] of next) {
      const value = [...names].join(' ');
      if (el.getAttribute(peer) !== value) el.setAttribute(peer, value);
    }
  }
  function indexParents() {
    peersDirty = false;
    // The source sheet and its color fallback generally contain the same
    // sibling tests. Evaluate them once, retaining both owners for removal.
    gapTests.clear();
    for (const conditions of containers.values()) for (const {scope, test, name} of conditions) {
      if (!gapTests.has(scope)) gapTests.set(scope, new Map());
      gapTests.get(scope).set(test, name);
    }
    peerParents = [...gapTests.keys()].join(', ');
    const parents = new Set(markedParents.keys());
    if (peerParents) for (const el of document.querySelectorAll(peerParents)) parents.add(el);
    syncPeers(parents);
  }
  function collectPeers(record, parents) {
    if (!peerParents) return;
    const {target, attributeName} = record;
    const add = parent => {
      if (parent && (markedParents.has(parent) || parent.matches(peerParents))) parents.add(parent);
    };
    const el = target.nodeType === 1 ? target : target.parentElement;
    if (!el) return;
    // Only the container, its direct children and a row's direct slot can
    // affect these predicates. Deep Markdown updates do not scan the flow.
    if (record.type === 'childList' || attributeName === 'class' || attributeName === 'data-slot') add(el);
    add(el.parentElement);
    if (attributeName === 'data-slot' || el.matches(slot)) add(el.parentElement?.parentElement);
    for (const node of record.addedNodes) {
      if (node.nodeType !== 1) continue;
      const inspect = candidate => {
        if (candidate.hasAttribute(peer)) candidate.removeAttribute(peer);
        if (candidate.matches(peerParents)) parents.add(candidate);
      };
      inspect(node);
      if (node.childElementCount) for (const child of node.querySelectorAll(peerParents + ',[' + peer + ']')) inspect(child);
    }
  }
  // A later user or steering sibling hides the earlier message's actions.
  // Markdown edits below a row cannot change this sibling relationship.
  const authored = ':is([data-chat-flow-kind="user"], [data-chat-flow-kind="steering"])';
  const earlier = 'data-dsh-host-earlier-message';
  const authoredRules = new Set();
  const earlierRows = new Set();
  function setEarlier(row, value) {
    row.toggleAttribute(earlier, value);
    if (value) earlierRows.add(row);
    else earlierRows.delete(row);
  }
  function updateSiblings(parent) {
    let later = false;
    for (let row = parent.lastElementChild; row; row = row.previousElementSibling) {
      if (row.matches(authored)) {
        setEarlier(row, later);
        later = true;
      } else if (row.hasAttribute(earlier)) setEarlier(row, false);
    }
  }
  function collectSiblings(record, nodes, parents) {
    if (record.attributeName === 'data-chat-flow-kind') {
      parents.add(record.target.parentElement);
    } else if (nodes.length) {
      for (const node of nodes) {
        if (node.matches(authored) || node.hasAttribute(earlier)) parents.add(record.target);
        if (!node.childElementCount) continue;
        for (const row of node.querySelectorAll(authored + ',[' + earlier + ']')) parents.add(row.parentElement);
      }
    }
  }
  function updateRow(row) {
    const slots = row.isConnected && row.ownerDocument === document
      ? Array.from(row.children).filter(child => child.matches(slot)) : [];
    let marked = false;
    for (const [, attribute, matches] of slotStates) {
      const value = slots.some(matches);
      row.toggleAttribute(attribute, value);
      marked ||= value;
    }
    if (marked) markedRows.add(row);
    else markedRows.delete(row);
  }
  function collectRows(record, nodes, rows) {
    const {target, attributeName} = record;
    const element = target.nodeType === 1 ? target : target.parentElement;
    if (!element) return;
    if (attributeName === 'data-slot') {
      if (record.oldValue === 'conversation.chat.node' || element.matches(slot)) rows.add(element.parentElement);
    } else if (attributeName === batch) {
      if (element.parentElement?.matches(slot)) rows.add(element.parentElement.parentElement);
    } else if (!attributeName) {
      if (element.matches(slot)) rows.add(element.parentElement);
      for (const node of nodes) {
        if (node.matches(slot)) rows.add(element);
        // A cloned row can carry a stale marker after its slot was removed.
        if (node.matches(rowSelector)) rows.add(node);
        if (!node.childElementCount) continue;
        for (const child of node.querySelectorAll(slot + ',' + rowSelector)) {
          if (child.matches(slot)) rows.add(child.parentElement);
          if (child.matches(rowSelector)) rows.add(child);
        }
      }
    }
  }
  let serial = 0;
  function sync(binding) {
    const next = new Set();
    for (const element of document.querySelectorAll(binding.target)) {
      if (element.querySelector(binding.source)) next.add(element);
    }
    for (const element of binding.marked) if (!next.has(element)) element.removeAttribute(binding.attribute);
    for (const element of next) if (!binding.marked.has(element)) element.setAttribute(binding.attribute, '');
    binding.marked = next;
  }
  function release(rule, row) {
    if (rule.selectorText === row.selector) rule.selectorText = row.original;
    columnRules.get(rule)?.remove();
    if (columnRules.delete(rule) && !columnRules.size) {
      columns.disconnect();
      for (const root of bounded) root.removeAttribute(bound);
      bounded.clear();
    }
    if (containers.delete(rule)) peersDirty = true;
    if (authoredRules.delete(rule) && !authoredRules.size) {
      for (const element of earlierRows) element.removeAttribute(earlier);
      earlierRows.clear();
    }
    if (slotRules.delete(rule) && !slotRules.size) {
      for (const element of markedRows) {
        for (const [, attribute] of slotStates) element.removeAttribute(attribute);
      }
      markedRows.clear();
    }
    for (const binding of row.owned) {
      for (const element of binding.marked) element.removeAttribute(binding.attribute);
      bindings.delete(binding);
      bindingSelector = '';
    }
    localized.delete(rule);
  }
  function localize(sheet) {
    const rules = sheet?.cssRules;
    if (!rules) return;
    // Palette fallbacks are inserted immediately after their source.
    const owner = sheet.ownerNode;
    const plugin = (owner?.hasAttribute?.('data-dsh-color-mix-fallback') ?
      owner.previousElementSibling : owner)?.dataset?.plugin;
    function visit(list) {
      for (const rule of list) {
        if (rule instanceof CSSGroupingRule) {visit(rule.cssRules); continue;}
        const original = rule.selectorText;
        if (!original || localized.has(rule)) continue;
        if (plugin === '@deepseek-ai/dsh-client-ui-conversation' && owner?.dataset?.plugin) {
          localizeColumn(rule, original, sheet);
        }
        const narrowed = narrowPeers(rule, original, plugin);
        if (narrowed === original && !original.includes(':has(')) continue;
        // :has(~ :is(...)) and the replacement each have specificity 0,1,0.
        const siblingSelector = narrowed.split(authored + ':has(~ ' + authored + ')')
          .join(authored + '[' + earlier + ']');
        let selector = siblingSelector;
        const owned = [];
        for (const [pattern, attribute] of slotStates) {
          // Both :empty and the steering attribute contribute one class
          // specificity unit in addition to the slot attribute.
          selector = selector.split(pattern).join('[' + attribute + '][' + attribute + ']');
        }
        const usesSlots = selector !== siblingSelector;
        for (const predicate of predicates) {
          if (predicate.property && rule.style.getPropertyValue(predicate.property).trim() !== 'none') continue;
          selector = selector.replace(predicate.pattern, (_, target, source) => {
            const attribute = predicate.attribute + '-' + ++serial;
            owned.push({attribute, target, source: typeof source === 'string' ? source : predicate.source,
              marked: new Set()});
            const marker = '[' + attribute + ']';
            return target + (predicate.double ? marker + marker : marker);
          });
        }
        if (selector !== original) {
          rule.selectorText = selector;
          localized.set(rule, {original, selector: rule.selectorText, sheet, owned});
          if (siblingSelector !== narrowed) {
            if (!authoredRules.size) {
              const parents = new Set(Array.from(document.querySelectorAll(authored), el => el.parentElement));
              for (const parent of parents) if (parent) updateSiblings(parent);
            }
            authoredRules.add(rule);
          }
          if (usesSlots) {
            if (!slotRules.size) {
              for (const child of document.querySelectorAll(slot)) updateRow(child.parentElement);
            }
            slotRules.add(rule);
          }
          for (const binding of owned) {bindings.add(binding); bindingSelector = ''; sync(binding);}
        }
      }
    }
    visit(rules);
  }
  function localizeNode(node) {
    if (!(node instanceof Element) || !node.sheet) return;
    try {
      localize(node.sheet);
    }
    catch (error) {if (error.name !== 'SecurityError') throw error;}
  }
  function localizeLoaded(event) {
    if (event.target instanceof HTMLLinkElement) localizeNode(event.target);
  }
  // Source and fallback sheets can each have several rules watching the
  // same elements. Search each changed subtree once, even on removal.
  function collectBindings(nodes, dirty) {
    if (!bindingSelector) {
      const selectors = new Set();
      for (const {target, source} of bindings) {selectors.add(target); selectors.add(source);}
      bindingSelector = [...selectors].join(',');
    }
    function match(element) {
      for (const binding of bindings) {
        if (element.matches(binding.target) || element.matches(binding.source)) dirty.add(binding);
      }
    }
    for (const node of nodes) {
      if (node.matches(bindingSelector)) match(node);
      if (node.childElementCount) for (const element of node.querySelectorAll(bindingSelector)) match(element);
    }
  }
  const changes = new MutationObserver(records => {
    const dirty = new Set();
    const rows = new Set();
    const parents = new Set(), gapParents = new Set();
    for (const record of records) {
      const {target, addedNodes, removedNodes, attributeName, oldValue} = record;
      const nodes = [...addedNodes, ...removedNodes].filter(node => node.nodeType === 1);
      collectPeers(record, gapParents);
      if (slotRules.size) collectRows(record, nodes, rows);
      if (authoredRules.size) collectSiblings(record, nodes, parents);
      if (nodes.length && bindings.size) collectBindings(nodes, dirty);
      if (attributeName) for (const binding of bindings) {
        if (attributeName === 'class') {
          // Only a class named by this predicate can change its membership.
          const name = (binding.target + binding.source).match(/\.([\w-]+)/)?.[1];
          if (name && target.classList.contains(name) !== (oldValue ?? '').split(/\s+/).includes(name)) dirty.add(binding);
        } else {
          const key = '[' + attributeName + ']';
          if (binding.target === key || binding.source.includes(key)) dirty.add(binding);
        }
      }
      if (target.nodeType === 1) localizeNode(target);
      else if (target.parentElement?.tagName === 'STYLE') localizeNode(target.parentElement);
      for (const node of addedNodes) localizeNode(node);
    }
    if (records.some(record => record.removedNodes.length)) {
      for (const root of bounded) if (root.getRootNode() !== document) syncColumn(root);
      for (const parent of markedParents.keys()) if (parent.getRootNode() !== document) gapParents.add(parent);
    }
    for (const [rule, row] of localized) {
      const owner = row.sheet.ownerNode;
      if (!owner?.isConnected || owner.sheet !== row.sheet || rule.parentStyleSheet !== row.sheet) release(rule, row);
    }
    for (const binding of dirty) if (bindings.has(binding)) sync(binding);
    if (slotRules.size) for (const row of rows) if (row) updateRow(row);
    if (peersDirty) indexParents();
    else if (gapParents.size) syncPeers(gapParents);
    if (authoredRules.size && parents.size) {
      for (const row of earlierRows) {
        if (!row.isConnected || row.ownerDocument !== document || !row.matches(authored)) setEarlier(row, false);
      }
      for (const parent of parents) if (parent?.isConnected && parent.ownerDocument === document) updateSiblings(parent);
    }
  });
  function start() {
    for (const node of document.querySelectorAll('style,link[rel~="stylesheet"]')) localizeNode(node);
    if (peersDirty) indexParents();
    changes.observe(document, {subtree: true, childList: true, characterData: true, attributes: true,
      attributeOldValue: true, attributeFilter: [overlay, following, 'class', 'data-conversation-scroll', 'data-slot', batch, 'data-chat-flow-kind', 'data-chat-group-part', 'hidden']});
    document.addEventListener('load', localizeLoaded, true);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, {once: true});
  else start();
  window.addEventListener('pagehide', () => {
    changes.disconnect();
    document.removeEventListener('load', localizeLoaded, true);
    for (const [rule, row] of localized) release(rule, row);
    if (peersDirty) indexParents();
  });
  window.addEventListener('pageshow', event => {if (event.persisted) start();});
})();

// Pinned HoverCard previews live in a portal, outside the chat scrollport.
// On Blink 108 a moving preview can take the next wheel tick from the file
// row under a stationary mouse. Let the chat keep that gesture, without
// intercepting any wheel events or changing scrolling inside the preview.
(() => {
  if (typeof document === 'undefined' || CSS.supports('anchor-name: --dsh-native')) return;
  const paused = 'data-dsh-host-paused-preview';
  const settled = 'data-dsh-host-closed-dock';
  const panelSelector = '[data-sidebar-right-panel]';
  const ready = 'data-dsh-host-measured';
  const later = '[data-review-view="unified"]:not([data-review-wrap]) > section > ' +
    '[data-diff-line]:nth-child(n+65):nth-last-child(n+33)';
  const sheet = document.createElement('style');
  sheet.textContent = `
    [data-changes-hover-preview] ${later}:not([${ready}]) {
      content-visibility: auto;
      contain-intrinsic-height: 22px;
    }
    [${paused}],
    [data-sidebar-right-panel][aria-hidden="true"]:not([data-sidebar-right-open])[${settled}]
      [data-dockkit-host="dock"] :is(
        [data-changes-review] [data-review-view],
        [data-textpreview-body] [data-code-preview] [data-code-block-content]
      ) {
      display: none !important;
    }`;
  // The wheel can start during the preview's 500 ms dwell. Blink may not
  // deliver the actual pointer leave until *after* mounting the entire diff.
  // Use the HoverCard's normal leave/enter path to restart just that dwell
  // after scrolling, keeping the button clickable throughout the gesture.
  let pending;
  function deferPreview(button, scroll, event) {
    if (pending?.button === button) {pending.extend(); return;}
    pending?.clear();
    const anchor = button.parentElement;
    const pointer = {bubbles: true, pointerType: 'mouse', isPrimary: true,
      clientX: event.clientX, clientY: event.clientY};
    let timer;
    function extend() {
      clearTimeout(timer);
      timer = setTimeout(() => {
        clear();
        if (anchor.isConnected && anchor.matches(':hover') &&
            anchor.contains(document.elementFromPoint(pointer.clientX, pointer.clientY))) {
          anchor.dispatchEvent(new PointerEvent('pointerover', pointer));
        }
      }, 180);
    }
    function clear() {
      clearTimeout(timer);
      scroll.removeEventListener('scroll', extend);
      anchor.removeEventListener('pointerleave', clear);
      anchor.removeEventListener('pointerdown', clear, true);
      anchor.removeEventListener('click', clear, true);
      pending = undefined;
    }
    pending = {button, clear, extend};
    scroll.addEventListener('scroll', extend, {passive: true});
    anchor.addEventListener('pointerleave', clear);
    anchor.addEventListener('pointerdown', clear, true);
    anchor.addEventListener('click', clear, true);
    extend();
    anchor.dispatchEvent(new PointerEvent('pointerout', {...pointer, relatedTarget: scroll}));
  }
  function previewCard() {
    // HoverCard mounts a span directly on body. Avoid searching the entire
    // transcript on every wheel tick when there is no preview.
    for (let portal = document.body.lastElementChild; portal; portal = portal.previousElementSibling) {
      if (portal.tagName !== 'SPAN') continue;
      const preview = portal.querySelector('[data-changes-hover-preview]');
      if (preview) return preview.parentElement;
    }
  }
  // While "loading" grows into a full diff above its row, Blink can hit
  // test the new height at the old top before the anchor is repositioned.
  // Clip only that transient overflow. The card still measures at full size.
  let loading;
  function finishLoading() {
    heights.disconnect();
    if (loading && loading.card.style.clipPath === loading.clip) loading.card.style.removeProperty('clip-path');
    loading = undefined;
  }
  const heights = new ResizeObserver(([entry]) => {
    if (entry.target !== loading?.card) return;
    if (!loading.status.isConnected) {finishLoading(); return;}
    const height = entry.borderBoxSize[0].blockSize;
    if (!height) return;
    entry.target.style.clipPath = `inset(-32px -32px calc(100% - ${height + 8}px) -32px)`;
    loading.clip = entry.target.style.clipPath;
  });
  // Only the unwrapped hover diff has fixed 22px single lines. Blink can
  // lay out the visible text immediately. Restore normal sizing in batches,
  // including the horizontal extent of long lines far outside the viewport.
  let active, gesture;
  function watchPreview(card) {
    const preview = card.querySelector('[data-changes-hover-preview]');
    const status = preview.querySelector(':scope > [role="status"]');
    if (status && !card.style.clipPath) {
      loading = {card, status};
      heights.observe(card);
    }
    let frame, rows, index;
    function measure() {
      if (!card.isConnected || card.hasAttribute('data-closing') || card.hasAttribute(paused)) return;
      const end = Math.min(index + 80, rows.length);
      for (; index < end; index++) rows[index].toggleAttribute(ready, true);
      if (index < rows.length) frame = requestAnimationFrame(measure);
    }
    function changed(records) {
      cancelAnimationFrame(frame);
      if (!rows || records.some(record => record.type === 'childList')) {
        rows = preview.querySelectorAll(later);
        index = 0;
      }
      // Give the first visible frame a chance to paint before measuring
      // more rows. Dismissal or scrolling away cancels the remaining work.
      if (index < rows.length) frame = requestAnimationFrame(() => {frame = requestAnimationFrame(measure);});
    }
    const contents = new MutationObserver(changed);
    contents.observe(preview, {childList: true});
    contents.observe(card, {attributeFilter: [paused, 'data-closing']});
    changed();
    return {card, dispose() {
      cancelAnimationFrame(frame);
      contents.disconnect();
      finishLoading();
      if (card.isConnected) for (const row of rows) row.removeAttribute(ready);
    }};
  }
  function syncPreview() {
    const card = previewCard();
    if (active?.card === card) return;
    active?.dispose();
    active = card && watchPreview(card);
    if (card) gesture?.pause();
  }
  const portals = new MutationObserver(syncPreview);
  function wheel(event) {
    if (!event.deltaY || event.ctrlKey || event.shiftKey) return;
    // A slow mount can delay the first wheel event until the compositor
    // has already scrolled the triggering row out from under the pointer.
    const scroll = event.target.closest?.('[data-conversation-scroll]');
    if (!scroll) return;
    let card = active?.card;
    if (!card) {
      const button = event.target.closest('[data-changed-files][data-single] button, [data-changed-files] li button');
      if (!button || button.parentElement?.tagName !== 'SPAN') return;
      if (event.deltaY < 0 ? scroll.scrollTop <= 0 : scroll.scrollTop + scroll.clientHeight >= scroll.scrollHeight) return;
      deferPreview(button, scroll, event);
    } else if (card.hasAttribute(paused)) return;
    gesture?.clear();
    const {clientX, clientY} = event;
    // A render already queued at dwell expiry can mount after the first
    // scroll. Apply the same pause if it arrives during this gesture.
    let scrolling = false;
    function pause() {
      if (!scrolling) return;
      if (!card?.isConnected) card = active?.card;
      card?.toggleAttribute(paused, true);
    }
    function moved() {
      scrolling = true;
      pause();
      clearTimeout(timer);
      timer = setTimeout(clear, 300);
    }
    function resume(next) {
      if (next.clientX !== clientX || next.clientY !== clientY) clear();
    }
    scroll.addEventListener('scroll', moved, {passive: true});
    document.addEventListener('pointermove', resume, true);
    // The portal normally unmounts after the pointer leaves the anchor.
    // Bound the lifetime for a short scroll that stays inside the same row.
    function clear() {
      clearTimeout(timer);
      scroll.removeEventListener('scroll', moved);
      document.removeEventListener('pointermove', resume, true);
      card?.removeAttribute(paused);
      gesture = undefined;
    }
    let timer = setTimeout(clear, 300);
    gesture = {clear, pause};
  }

  // In the software renderer translated, visibility:hidden diffs and code
  // previews still participate in ScrollLayer and Paint on every chat scroll.
  // Hide the scrollport itself after the slide. Hiding its children instead
  // would collapse the scroll range and discard the reader's position.
  function syncDock(panel) {
    panel.removeAttribute(settled);
    if (panel.hasAttribute('data-sidebar-right-open')) return;
    const dock = panel.querySelector('[data-dockkit-host="dock"]');
    if (!dock) return;
    const animations = dock.getAnimations().filter(a => a.transitionProperty === 'visibility');
    const close = () => {
      if (sheet.isConnected && panel.isConnected && !panel.hasAttribute('data-sidebar-right-open') &&
          panel.contains(dock) && getComputedStyle(dock).visibility === 'hidden') panel.setAttribute(settled, '');
    };
    if (animations.length) Promise.allSettled(animations.map(a => a.finished)).then(close);
    else close();
  }
  const docks = new MutationObserver(records => {
    for (const {target} of records) if (target.matches(panelSelector)) syncDock(target);
  });
  function start() {
    document.head.append(sheet);
    syncPreview();
    portals.observe(document.body, {childList: true});
    document.addEventListener('wheel', wheel, {capture: true, passive: true});
    for (const panel of document.querySelectorAll(panelSelector)) syncDock(panel);
    docks.observe(document, {subtree: true, attributes: true, attributeFilter: ['data-sidebar-right-open']});
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, {once: true});
  else start();
  window.addEventListener('pagehide', () => {
    portals.disconnect();
    pending?.clear();
    gesture?.clear();
    active?.dispose();
    active = undefined;
    docks.disconnect();
    document.removeEventListener('wheel', wheel, true);
    sheet.remove();
    for (const panel of document.querySelectorAll('[' + settled + ']')) panel.removeAttribute(settled);
  });
  window.addEventListener('pageshow', event => {if (event.persisted) start();});
})();
