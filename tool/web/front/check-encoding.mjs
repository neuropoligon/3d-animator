import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

//#GPT: check UI sources and both catalogues without changing files.
function check(path) {
  const bytes = readFileSync(path);
  const text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes);
  if (text.startsWith('\uFEFF') || text.includes('\uFFFD')) throw Error(path);
  if (path.endsWith('.json')) return Object.keys(JSON.parse(text)).sort();
}
const keys = ['ru', 'en'].map(code => check('../../lang/' + code + '.json'));
if (JSON.stringify(keys[0]) !== JSON.stringify(keys[1])) throw Error('UI catalogue key mismatch');
for (const path of readdirSync('src', { recursive: true })) {
  if (/\.(tsx?|css)$/.test(path)) check(join('src', path));
}
console.log('UTF-8 OK', keys[0].length, 'keys');
