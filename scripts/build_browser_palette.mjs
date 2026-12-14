/** Build an optional lookup for the frozen frontend. Never execute bundle JS.
 * A missed pattern only costs a cache miss. The runtime checks every input.
 */
import {readFile, writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {runInNewContext} from 'node:vm';

const root = new URL('../', import.meta.url);
const directory = new URL('dsh/host/browser_compat/', root);
const output = new URL('palette.json', directory);
const hash = value => createHash('sha256').update(value).digest('hex');
const manifest = JSON.parse(await readFile(new URL('scripts/frontend-inputs.json', root), 'utf8'));
const math = (await readFile(new URL('color-math.js', directory), 'utf8')).replaceAll('\r\n', '\n');
const {mix, rgba} = runInNewContext(math + '\n;({mix,rgba})');
const expressions = new Set(), sources = {};
const light = new Map(), overrides = new Map();
for (const {path, sha256} of [...manifest.files, ...manifest.client_files]) {
  if (!/\.(css|js)$/.test(path)) continue;
  const bytes = await readFile(new URL(path, root));
  if (hash(bytes) !== sha256) throw Error('Changed frontend input: ' + path);
  const text = bytes.toString('utf8');
  const theme = path === 'packages/client/ui-theme/lib/client.js';
  if (!theme && !text.includes('color-mix(')) continue;
  sources[path] = sha256;
  if (theme) {
    for (const [, dark, block] of text.matchAll(/\bbody(\[data-ds-dark-theme\])?\{([^{}]*)\}/g)) {
      for (const [, key, value] of block.matchAll(/(?:^|;)\s*(--[\w-]+)\s*:\s*([^;]+)/g)) {
        (dark ? overrides : light).set(key, value.trim());
      }
    }
  }
  for (const match of text.matchAll(/color-mix\(/g)) {
    let end = match.index + 10, depth = 1;
    while (end < text.length && depth && end - match.index < 2048) {
      const char = text[end++];
      if (char === '(') depth++;
      if (char === ')') depth--;
    }
    if (!depth) expressions.add(text.slice(match.index, end));
  }
}
function resolve(definitions, key) {
  const seen = new Set();
  while (definitions.has(key) && !seen.has(key)) {
    seen.add(key);
    const value = definitions.get(key);
    const alias = /^var\((--[\w-]+)\)$/.exec(value);
    if (!alias) return value.includes('(') ? null : value;
    key = alias[1];
  }
  return null;
}
const themes = [light, new Map([...light, ...overrides])];
const rows = [], dynamic = [];
for (const expression of [...expressions].sort()) {
  const keys = [...new Set(expression.match(/--[\w-]+/g))];
  const variants = [];
  for (const theme of themes) {
    const inputs = keys.map(key => [key, resolve(theme, key)]);
    if (!inputs.length || inputs.some(([, value]) => !value)) continue;
    try {
      const color = rgba(mix(expression, Object.fromEntries(inputs)));
      const variant = [inputs, color];
      if (JSON.stringify(variant) !== JSON.stringify(variants[0])) variants.push(variant);
    } catch { /* Unrecognized syntax stays on the runtime path. */ }
  }
  if (variants.length) rows.push([expression, variants]);
  else dynamic.push(expression);
}
if (!rows.length) throw Error('No frozen theme variants resolved');
const record = {version: 1, upstream: manifest.target_upstream, math: hash(math), sources, dynamic, rows};
const rendered = JSON.stringify(record, null, 2) + '\n';
if (process.argv[2] === '--check') {
  if ((await readFile(output, 'utf8')).replaceAll('\r\n', '\n') !== rendered)
    throw Error('Stale palette. Regenerate with node scripts/build_browser_palette.mjs');
} else if (process.argv.length === 2) await writeFile(output, rendered);
else throw Error('Usage: node scripts/build_browser_palette.mjs [--check]');
console.log(JSON.stringify({upstream: record.upstream, generated: rows.length, dynamic}));
