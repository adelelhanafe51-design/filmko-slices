// tools/cat_fix_meta.mjs - fill story/cast/genre on titles that are already in the index.
// The new titles get TMDb from the seed chain, but old entries are frozen (catalog_add keeps them
// byte-identical), so the only way to give them the same metadata is to rewrite their sealed _c here.
// Source: tools/cat_meta_tmdb2.json (tmdb_meta_fill.mjs, same run). Only empty fields are filled,
// only the listed ids change, and every other entry must stay byte-identical or nothing is written.
import fs from 'node:fs';
import { sealEnc, sealDec } from './fs.mjs';

const KEY = process.env.SEAL_KEY;
if (!KEY) { console.error('SEAL_KEY missing'); process.exit(1); }
const MAPF = process.argv[2] || 'tools/cat_meta_tmdb2.json';
let map = {};
try { map = JSON.parse(fs.readFileSync(MAPF, 'utf8')); } catch { console.log('no ' + MAPF + ': nothing to do'); process.exit(0); }
const p = 'work/cat/index.json';
if (!fs.existsSync(p)) { console.log('cat_fix_meta: no build in this run - nothing to patch'); process.exit(0); }
const idx = JSON.parse(fs.readFileSync(p, 'utf8'));
const before = JSON.stringify(idx.titles);
const FIELDS = ['story', 'cast', 'genre', 'rating', 'year'];
const out = [];
const changed = new Set();
let filled = 0, storyN = 0, castN = 0, haveStory = 0, haveCast = 0;
for (const t of idx.titles || []) {
  let m = {};
  try { m = sealDec(KEY, t.id, t.d?._c || ''); } catch { out.push(t); continue; }
  if (String(m.story || '').trim()) haveStory++;
  if (String(m.cast || '').trim()) haveCast++;
  const src = map[t.id];
  if (!src) { out.push(t); continue; }
  let ch = false;
  for (const f of FIELDS) {
    if (String(m[f] == null ? '' : m[f]).trim()) continue;
    const v = src[f];
    if (v === undefined || v === null || String(v).trim() === '') continue;
    m[f] = v; ch = true;
  }
  if (!ch) { out.push(t); continue; }
  if (String(m.story || '').trim()) { haveStory++; storyN++; }
  if (String(m.cast || '').trim()) { haveCast++; castN++; }
  delete m.published;
  out.push({ ...t, d: { ...t.d, _c: sealEnc(KEY, t.id, m) } });
  changed.add(t.id);
  filled++;
}
const total = out.length;
console.log(`cat_fix_meta: filled=${filled} (story+${storyN} cast+${castN}) | live coverage: story=${haveStory}/${total} cast=${haveCast}/${total}`);
if (!filled) process.exit(0);
const untouchedBefore = JSON.parse(before).filter((t) => !changed.has(t.id)).map((t) => JSON.stringify(t));
const untouchedAfter = out.filter((t) => !changed.has(t.id)).map((t) => JSON.stringify(t));
if (JSON.stringify(untouchedBefore) !== JSON.stringify(untouchedAfter)) { console.error('VERIFY FAIL: an entry that was not changed moved, nothing written'); process.exit(2); }
if (out.length !== JSON.parse(before).length) { console.error('VERIFY FAIL: title count changed, nothing written'); process.exit(2); }
idx.titles = out;
idx.at = Date.now();
fs.writeFileSync(p, JSON.stringify(idx));
console.log(`cat_fix_meta: index rewritten (${total} titles)`);
