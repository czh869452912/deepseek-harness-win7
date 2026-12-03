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
function splitTop(value){
 let depth=0,start=0,rows=[];
 for(let index=0;index<value.length;index++){
  if(value[index]==='(')depth++;else if(value[index]===')')depth--;
  else if(value[index]===','&&depth===0){rows.push(value.slice(start,index).trim());start=index+1;}
  if(depth<0)throw new TypeError('Unbalanced color expression');
 }
 if(depth)throw new TypeError('Unbalanced color expression');
 rows.push(value.slice(start).trim());return rows;
}
function mix(value,variables,seen=new Set()){
 value=value.trim();
 if(!value){const error=new TypeError('Unset custom color');error.cssInvalid=true;throw error;}
 if(value.startsWith('var(')&&value.endsWith(')')){
  const parts=splitTop(value.slice(4,-1)),key=parts[0];
  if(seen.has(key))throw new TypeError('Cyclic custom color');
  const next=variables[key]?.trim()?variables[key]:parts[1];if(next===undefined){const error=new TypeError('Missing custom color '+key);error.cssInvalid=true;throw error;}
  return mix(next,variables,new Set([...seen,key]));
 }
 if(value.startsWith('color-mix(')&&value.endsWith(')')){
  const args=splitTop(value.slice(10,-1));if(args.length!==3||args[0]!=='in srgb')throw new TypeError('Only two sRGB colors supported by this host adapter');
  const entries=args.slice(1).map(part=>{
    const match=part.match(/(?:\s+|(?<=\)))([+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+))%$/);
    return {color:mix(match?part.slice(0,match.index):part,variables,seen),percent:match?Number(match[1])/100:null};
  });
  let [p,q]=entries.map(row=>row.percent);
  if(p===null&&q===null)p=q=.5;else if(p===null)p=1-q;else if(q===null)q=1-p;
  if(p<0||q<0||p>1||q>1||p+q<=0)throw new TypeError('Invalid mix percentage');
  const sum=p+q,multiplier=Math.min(sum,1);p/=sum;q/=sum;
  const [a,b]=entries.map(row=>row.color),alpha=a[3]*p+b[3]*q;
  return [...a.slice(0,3).map((component,index)=>alpha?(component*a[3]*p+b[index]*b[3]*q)/alpha:0),alpha*multiplier];
 }
 if(/^transparent$/i.test(value))return [0,0,0,0];
 if(/^white$/i.test(value))return [1,1,1,1];
 if(/^black$/i.test(value))return [0,0,0,1];
 if(/^#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$/i.test(value)){
  const hex=value.length<=5?[...value.slice(1)].map(digit=>digit+digit):value.slice(1).match(/../g);
  const channels=hex.map(pair=>parseInt(pair,16)/255);
  if(channels.length===3)channels.push(1);
  return channels;
 }
 const rgb=value.match(/^rgba?\(([^)]+)\)$/);if(rgb){const parts=rgb[1].split(',').map(Number);if(parts.length===3)parts.push(1);if(parts.length!==4||parts.some(v=>!Number.isFinite(v)))throw new TypeError('Invalid color');return [...parts.slice(0,3).map(v=>v/255),parts[3]];}
 throw new TypeError('Unobserved color syntax '+value);
}
function rgba(color){return `rgba(${color.slice(0,3).map(v=>(v*255).toFixed(8)).join(',')},${color[3].toFixed(8)})`;}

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
function inspectDocumentStyles(visit) {
  let readable = !document.adoptedStyleSheets?.length;
  function inspect(rules) {
    for (const rule of rules) {
      if (rule instanceof CSSImportRule) {
        if (rule.styleSheet) inspect(rule.styleSheet.cssRules);
        else readable = false;
      } else if (rule instanceof CSSGroupingRule) inspect(rule.cssRules);
      else visit(rule);
    }
  }
  for (const sheet of document.styleSheets) {
    try {inspect(sheet.cssRules);}
    catch {readable = false;}
  }
  return readable;
}

// At a child that inherits the stroke color, the four derived tokens compute
// to the same values as on its parent. Keep the original declarations at each
// potential rebind and retain their specificity, cascade position and values.
function scopeElevationRules(managed, externalScopes) {
  const original = 'body, body *';
  const prefix = '--dsw-elevation-';
  const derived = ['stroke', 'panel', 'prominent', 'soft'].map(name => prefix + name);
  const inline = `[style*="${prefix}"], ${escapedInlineDeclarations}`;
  const sources = new Set([inline, `:is(${inline}) > *`]);
  const found = new Set();
  let supported = !externalScopes;
  const readable = inspectDocumentStyles(rule => {
    if (rule instanceof CSSStyleRule) {
      const {style, selectorText} = rule;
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

function indexPaletteScopes(tokens, externalScopes) {
  if (externalScopes) return null;
  const sources = new Set([':root', '[style*="container" i]', escapedInlineDeclarations]);
  const dependencies = new Set(tokens), rules = [], definitions = new Map(), other = [];
  const readable = inspectDocumentStyles(rule => {
    if (!(rule instanceof CSSStyleRule)) {other.push(rule); return;}
    rules.push(rule);
    for (const name of rule.style) if (name.startsWith('--')) {
      let values = definitions.get(name);
      if (!values) definitions.set(name, values = []);
      values.push(rule.style.getPropertyValue(name));
    }
  });
  let cacheable = readable;
  for (const token of dependencies) for (const value of definitions.get(token) ?? []) {
    if (/[\\]|\b(?:attr|env)\(/i.test(value)) cacheable = false;
    for (const match of value.matchAll(/var\(\s*(--[a-zA-Z0-9_-]+)/g)) dependencies.add(match[1]);
  }
  for (const token of dependencies) sources.add(`[style*="${token}"]`);
  const tokenNames = [...dependencies], selectors = new Set();
  const mayDefineScope = style => style.getPropertyValue('container-type') ||
    tokenNames.some(token => style.getPropertyValue(token));
  if (!readable) return null;
  for (const rule of rules) {
    if (!mayDefineScope(rule.style)) continue;
    const selector = rule.selectorText;
    if (/::|:(?:before|after|first-letter|first-line)\b/.test(selector) ||
        !CSS.supports(`selector(:is(${selector}))`)) return null;
    if (/:visited\b/.test(selector)) cacheable = false;
    sources.add(selector); selectors.add(selector);
  }
  for (const rule of other) if (
    (rule instanceof CSSKeyframesRule && Array.from(rule.cssRules).some(frame => mayDefineScope(frame.style))) ||
    (/^@property\b/.test(rule.cssText) && tokenNames.some(token => rule.cssText.includes(token)))
  ) return null;
  return {dependencies, selector: [...sources].join(', '), selectors: [...selectors], cacheable};
}

let externalScopes = false;
function installColorMix() {
  if (CSS.supports('color', 'color-mix(in srgb, red, blue)')) return {active: false, dispose() {}};
  let expressions = new Map(), active = new Map(), serial = 0, pending = false;
  const originals = new Map(), own = new WeakSet(), tokens = new Set();
  const loadedLinks = new WeakMap(), elevationRules = new Map();
  const resolvedPalettes = new Map();
  const saved = new WeakMap(), mediaListeners = new Map();
  let disposed = false, pendingFrame = 0, interactionFrame = 0, watchFrame = 0;
  let stylesDirty = true, mediaDirty = true;
  let scopeIndex = null, paletteState = null, forceRefresh = false;
  let changingElevation = false, hasAdoptedStyles = false;
  const written = new WeakMap(), properties = new WeakMap(), scopes = new Set(), errorKeys = new Set();
  const facts = {styles: 0, activeStyles: 0, styleScans: 0, expressions: 0, refreshes: 0, paletteResolutions: 0,
    invalidScopes: 0, mediaScans: 0, maxRefreshMs: 0, visited: 0, indexedScopes: false,
    unchangedScopes: 0, disposed: false, errors: []};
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
      const expression = text.slice(index, end);
      const dependencies = expression.match(/--[a-zA-Z0-9_-]+/g) || [];
      let replacement;
      if (!dependencies.length) {
        try {replacement = rgba(mix(expression, {}));}
        catch {}
      }
      if (replacement === undefined) {
        if (!active.has(expression)) active.set(expression, expressions.get(expression) ?? '--dsh-host-mix-' + serial++);
        for (const token of dependencies) tokens.add(token);
        replacement = 'var(' + active.get(expression) + ')';
      }
      out += text.slice(from, index) + replacement;
      from = end;
    }
    return out + text.slice(from);
  }
  function styles() {
    stylesDirty = false; facts.styleScans++;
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
    expressions = active;
    facts.expressions = expressions.size; facts.activeStyles = originals.size;
    changingElevation = true;
    try {scopeElevationRules(elevationRules, externalScopes);}
    finally {changingElevation = false;}
    scopeIndex = expressions.size ? indexPaletteScopes(tokens, externalScopes) : null;
    paletteState = null;
    facts.indexedScopes = scopeIndex !== null;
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
    const adopted = Boolean(document.adoptedStyleSheets?.length);
    if (adopted !== hasAdoptedStyles) {
      hasAdoptedStyles = adopted;
      stylesDirty = true;
    }
    if (stylesDirty) styles();
    facts.refreshes++; syncMedia();
    if (!expressions.size) {
      for (const element of [...scopes]) clear(element);
      if (containerObserver) containerObserver.disconnect();
      containers.clear(); unmeasured = 0;
      return;
    }
    for (const element of scopes) if (!element.isConnected) clear(element);
    for (const element of containers.keys()) if (!element.isConnected) trackContainer(element, 'normal');
    const elements = document.querySelectorAll(scopeIndex?.selector ?? '*');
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
    facts.visited = 0;
    // CSS custom properties inherit their computed value. Walk only possible
    // declarations and query containers in normal DOM order, then use the
    // closest indexed ancestor as the parent palette through unindexed nodes.
    // Keep all style reads ahead of writes to avoid repeated recalculation.
    for (const element of elements) {
      facts.visited++;
      if (!element.style || element.tagName === 'STYLE' || element.tagName === 'SCRIPT') continue;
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
    facts.maxRefreshMs = Math.max(facts.maxRefreshMs, performance.now() - started);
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
  function invalidateStyles() {stylesDirty = true; mediaDirty = true; schedule();}
  function syncMedia() {
    if (!mediaDirty) return;
    mediaDirty = false; facts.mediaScans++;
    const queries = new Set(['(prefers-color-scheme: dark)', '(forced-colors: active)']);
    function rules(rows) {for (const rule of rows) {if (rule.media?.mediaText) queries.add(rule.media.mediaText); if (rule.cssRules) rules(rule.cssRules);}}
    for (const sheet of document.styleSheets) {try {if (sheet.media.mediaText) queries.add(sheet.media.mediaText); rules(sheet.cssRules);} catch {}}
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
    for (const name of ['insertRule', 'deleteRule']) {
      observeCSSOM(prototype, name, 'value', target => {
        const owner = (target.parentStyleSheet || target).ownerNode;
        if (owner?.ownerDocument === document && owner.isConnected && !own.has(owner)) invalidateStyles();
      });
    }
  }
  observeCSSOM(CSSStyleRule.prototype, 'selectorText', 'set', rule => {
    if (!changingElevation) changedRule(rule);
  });
  for (const name of ['setProperty', 'removeProperty', 'cssText']) {
    observeCSSOM(CSSStyleDeclaration.prototype, name, name === 'cssText' ? 'set' : 'value', (style, [text]) => {
      if (style.parentRule && (name === 'cssText' || tokens.has(text) || scopeIndex?.dependencies.has(text) ||
          text === 'container' || text === 'container-type' || text === 'container-name' ||
          typeof text === 'string' && text.startsWith('--dsw-elevation-'))) {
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
  observeCSSOM(CSS, 'registerProperty', 'value', requireOriginalScopes);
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
    if (event.target.closest?.(menuSurfaces + ',' + menuTriggers)) scheduleMenuRefresh();
    else schedule();
  }
  const observer = new MutationObserver(records => {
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
      if (!isMenuMutation(record)) {schedule(); return;}
      menuChanged = true;
    }
    if (menuChanged) scheduleMenuRefresh();
  });
  observer.observe(document, {subtree: true, childList: true, characterData: true, characterDataOldValue: true, attributes: true,
    attributeFilter: ['class', 'style', 'dir', 'href', 'rel', 'media', 'type', 'title', 'nonce', 'disabled', 'data-theme', 'data-dsw-theme', 'data-ds-dark-theme']});
  for (const event of ['pointerover', 'pointerout', 'focusin', 'focusout']) document.addEventListener(event, onInteraction, true);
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
    for (const event of ['pointerover', 'pointerout', 'focusin', 'focusout']) document.removeEventListener(event, onInteraction, true);
    window.removeEventListener('resize', scheduleFull);
    for (const event of ['beforeprint', 'afterprint']) window.removeEventListener(event, scheduleFull);
    for (const media of mediaListeners.values()) media.removeEventListener('change', scheduleFull);
    mediaListeners.clear();
    for (const [rule, selector] of elevationRules) if (rule.selectorText === selector) rule.selectorText = 'body, body *';
    elevationRules.clear();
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
  if (typeof document === 'undefined' || CSS.supports('anchor-name: --dsh-native') ||
      !CSS.supports('contain-intrinsic-block-size', 'auto 1px')) return;

  const marker = '--dsh-host-history-block-size';
  const measuredAttribute = 'data-dsh-host-history-sized';
  const scrollSelector = '[data-conversation-scroll]';
  const flow = ':is([data-chat-flow], [data-slot="conversation.chat.flow"])';
  // These seats carry the upstream chat flow identities. Process groups and
  // rows supplied by other surfaces keep their ordinary layout.
  const seat = `[data-chat-flow-key][data-chat-turn]:is([data-chat-flow-kind="user"],
    [data-chat-group-part="response"],[data-chat-flow-kind="turn-process"],[data-chat-flow-kind="turn-tail"])`;
  const row = `${flow} > ${seat}`;
  const eligible = `${row}:not(:nth-last-child(-n+10),[hidden],[data-turn-process-hidden])`;
  const richContent = '.md-table-wide,img,svg[data-mermaid],video,iframe,canvas,[contenteditable],[data-menu-material]';
  const overlay = 'data-conversation-composer-overlay';
  const following = 'data-chat-following-tail';
  // Mirror three stable conversation states so old Blink does not walk
  // the editor and transcript subtrees to invalidate ancestor :has() rules.
  const predicates = [
    {pattern: /(\.[\w-]+):has\(\[data-conversation-composer-overlay\]\)/g,
      attribute: 'data-dsh-host-composer-overlay', source: `[${overlay}]`, bindings: new Map()},
    {pattern: /(\[data-conversation-scroll\]):has\((\.[\w-]+)\)/g,
      property: 'overscroll-behavior-y', attribute: 'data-dsh-host-chat-scroll', bindings: new Map()},
    {pattern: /(\[data-conversation-scroll\]):has\((\.[\w-]+\[data-chat-following-tail\])\)/g,
      property: 'overflow-anchor', attribute: 'data-dsh-host-chat-tail', source: `[${following}]`, bindings: new Map(), double: true},
  ];
  const localized = new Map();
  function syncPredicate(predicate) {
    const next = new Set();
    for (const [target, sources] of predicate.bindings) {
      for (const element of document.querySelectorAll(target)) {
        if ([...sources].some(source => element.querySelector(source))) next.add(element);
      }
    }
    for (const element of predicate.marked ?? []) if (!next.has(element)) element.removeAttribute(predicate.attribute);
    for (const element of next) if (!predicate.marked?.has(element)) element.setAttribute(predicate.attribute, '');
    predicate.marked = next;
  }
  function localize(sheet) {
    const rules = sheet?.cssRules;
    if (!rules) return;
    let changed = false;
    function visit(list) {
      for (const rule of list) {
        if (rule instanceof CSSGroupingRule) {visit(rule.cssRules); continue;}
        const original = rule.selectorText;
        if (!original?.includes(':has(')) continue;
        let selector = original;
        for (const predicate of predicates) {
          if (predicate.property && rule.style.getPropertyValue(predicate.property).trim() !== 'none') continue;
          selector = selector.replace(predicate.pattern, (_, target, source) => {
            let sources = predicate.bindings.get(target);
            if (!sources) predicate.bindings.set(target, sources = new Set());
            sources.add(typeof source === 'string' ? source : predicate.source);
            const marker = `[${predicate.attribute}]`;
            return target + (predicate.double ? marker + marker : marker);
          });
        }
        if (selector !== original) {
          localized.set(rule, [original, selector, sheet]);
          rule.selectorText = selector;
          changed = true;
        }
      }
    }
    visit(rules);
    return changed;
  }
  function localizeNode(node) {
    if (!(node instanceof Element) || !node.sheet) return;
    try {
      if (localize(node.sheet)) for (const predicate of predicates) syncPredicate(predicate);
    }
    catch (error) {if (error.name !== 'SecurityError') throw error;}
  }
  function localizeLoaded(event) {
    if (event.target instanceof HTMLLinkElement) localizeNode(event.target);
  }
  function affectsPredicate(node, predicate) {
    for (const [target, sources] of predicate.bindings) {
      if (node.matches(target) || node.querySelector(target)) return true;
      for (const source of sources) if (node.matches(source) || node.querySelector(source)) return true;
    }
    return false;
  }
  const sheet = document.createElement('style');
  sheet.textContent = `@media screen {
    [${measuredAttribute}]:not(:nth-last-child(-n+10),[hidden],[data-turn-process-hidden],:hover,:focus-within) {
      content-visibility: auto;
      contain-intrinsic-block-size: auto var(${marker});
    }
  }`;

  // Capture the natural block size before handing off to Chromium. The scroll
  // owner can keep using the original row boxes for history paging and jumps.
  const sized = new Set(), scrollports = new Map();
  let pending = 0;
  function measure() {
    pending = 0;
    for (const element of sized) if (!element.closest(scrollSelector) || !element.matches(row)) release(element);
    const measured = [];
    for (const port of scrollports.keys()) {
      for (const element of port.querySelectorAll(eligible)) {
        if (sized.has(element) || element.querySelector(richContent)) continue;
        const style = getComputedStyle(element);
        let height = parseFloat(style.blockSize);
        if (style.boxSizing === 'border-box') {
          height -= parseFloat(style.paddingBlockStart) + parseFloat(style.paddingBlockEnd) +
            parseFloat(style.borderBlockStartWidth) + parseFloat(style.borderBlockEndWidth);
        }
        if (height > 0) measured.push([element, height]);
      }
    }
    for (const [element, height] of measured) {
      element.style.setProperty(marker, height + 'px');
      element.setAttribute(measuredAttribute, '');
      sized.add(element);
    }
  }
  function schedule() {
    if (!pending) pending = requestAnimationFrame(measure);
  }
  function release(element) {
    if (!sized.delete(element)) return;
    element.removeAttribute(measuredAttribute);
    element.style.removeProperty(marker);
  }
  const sizes = new ResizeObserver(entries => {
    for (const {target, contentRect} of entries) {
      const width = contentRect.width, previous = scrollports.get(target);
      if (previous && previous !== width) {
        for (const element of sized) if (target.contains(element)) release(element);
        schedule();
      }
      scrollports.set(target, width);
    }
  });
  function syncScrollports() {
    for (const port of scrollports.keys()) if (!port.isConnected) {
      sizes.unobserve(port);
      scrollports.delete(port);
    }
    for (const port of document.querySelectorAll(scrollSelector)) if (!scrollports.has(port)) {
      scrollports.set(port, 0);
      sizes.observe(port);
    }
    for (const element of sized) if (!element.isConnected) release(element);
    schedule();
  }
  const changes = new MutationObserver(records => {
    const changedPredicates = new Set();
    for (const {target, addedNodes, removedNodes, attributeName} of records) {
      const nodes = [...addedNodes, ...removedNodes].filter(node => node.nodeType === 1);
      for (const predicate of predicates) {
        if ((attributeName && predicate.source === `[${attributeName}]`) ||
            nodes.some(node => affectsPredicate(node, predicate))) changedPredicates.add(predicate);
      }
      if (target.nodeType === 1) localizeNode(target);
      else if (target.parentElement?.tagName === 'STYLE') localizeNode(target.parentElement);
      for (const node of addedNodes) localizeNode(node);
      if ([...addedNodes, ...removedNodes].some(node => node.nodeType === 1 &&
          (node.matches(scrollSelector) || node.querySelector(scrollSelector)))) syncScrollports();
      const element = target.nodeType === 1 ? target : target.parentElement;
      if (!element || element.closest('[data-step-process]')) continue;
      if (element.matches(flow)) schedule();
      const updated = element.closest(seat);
      if (updated && sized.has(updated)) {release(updated); schedule();}
    }
    for (const predicate of changedPredicates) syncPredicate(predicate);
    if (changedPredicates.size) for (const [rule, [, , sheet]] of localized) {
      if (sheet.ownerNode && !sheet.ownerNode.isConnected) localized.delete(rule);
    }
  });
  function fontsChanged() {
    for (const element of sized) release(element);
    schedule();
  }
  function start() {
    document.head.append(sheet);
    for (const node of document.querySelectorAll('style,link[rel~="stylesheet"]')) localizeNode(node);
    changes.observe(document, {subtree: true, childList: true, characterData: true, attributes: true,
      attributeFilter: ['contenteditable', 'data-menu-material', 'data-mermaid', overlay, following]});
    document.addEventListener('load', localizeLoaded, true);
    document.fonts.addEventListener('loadingdone', fontsChanged);
    syncScrollports();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, {once: true});
  else start();
  window.addEventListener('pagehide', () => {
    changes.disconnect();
    sizes.disconnect();
    document.removeEventListener('load', localizeLoaded, true);
    document.fonts.removeEventListener('loadingdone', fontsChanged);
    cancelAnimationFrame(pending);
    pending = 0;
    for (const element of sized) release(element);
    scrollports.clear();
    for (const [rule, [original, selector]] of localized) if (rule.selectorText === selector) rule.selectorText = original;
    localized.clear();
    for (const predicate of predicates) {
      for (const element of predicate.marked ?? []) element.removeAttribute(predicate.attribute);
      predicate.marked = undefined;
      predicate.bindings.clear();
    }
    sheet.remove();
  });
  window.addEventListener('pageshow', event => {if (event.persisted) start();});
})();
