// tools/cat_fix_poster.mjs - fill the poster (and story) of titles whose sealed poster is empty.
// The map lives in tools/cat_posters_fix.json ({ "<titleId>": { "poster": "https://...", "story": "..." } }).
// Only the listed ids are touched, and only poster/story inside the sealed _c: every other entry stays
// byte-identical, otherwise nothing is written. No Firestore read, no delete.
import fs from 'node:fs';
import { sealEnc, sealDec } from './fs.mjs';

const KEY = process.env.SEAL_KEY;
if (!KEY) { console.error('SEAL_KEY missing'); process.exit(1); }
const MAPF = process.argv[2] || 'tools/cat_posters_fix.json';
let map = {};
try { map = JSON.parse(fs.readFileSync(MAPF, 'utf8')); } catch { console.log('no ' + MAPF + ': nothing to do'); process.exit(0); }
const p = 'work/cat/index.json';
if (!fs.existsSync(p)) { console.log('cat_fix_poster: no build in this run - nothing to patch'); process.exit(0); }
const idx = JSON.parse(fs.readFileSync(p, 'utf8'));
const before = JSON.stringify(idx.titles);
const out = [];
let fixed = 0, missing = 0;
for (const t of idx.titles || []) {
  const want = map[t.id];
  if (!want || !want.poster) { out.push(t); continue; }
  let m = {};
  try { m = sealDec(KEY, t.id, t.d?._c || ''); } catch { console.log('poster fix: cannot decode', t.id, '- left as is'); out.push(t); continue; }
  let changed = false;
  if (!String(m.poster || '').trim()) { m.poster = want.poster; changed = true; }
  if (!String(m.story || '').trim() && want.story) { m.story = want.story; changed = true; }
  if (!changed) { out.push(t); continue; }
  delete m.published;
  const d = { ...t.d, _c: sealEnc(KEY, t.id, m) };
  d.poster = m.poster; // the top level wins in Seal.open, so keep it equal to the sealed one
  out.push({ ...t, d });
  fixed++;
  console.log('poster filled', t.id, '|', m.name || '');
}
for (const id of Object.keys(map)) if (!out.some((t) => t.id === id)) { missing++; console.log('poster fix: id not in the index', id); }
if (!fixed) { console.log(`cat_fix_poster: fixed 0, missing ${missing}, index unchanged`); process.exit(0); }
const untouchedBefore = JSON.parse(before).filter((t) => !map[t.id]).map((t) => JSON.stringify(t));
const untouchedAfter = out.filter((t) => !map[t.id]).map((t) => JSON.stringify(t));
if (JSON.stringify(untouchedBefore) !== JSON.stringify(untouchedAfter)) { console.error('VERIFY FAIL: an entry outside the map changed, nothing written'); process.exit(2); }
if (out.length !== JSON.parse(before).length) { console.error('VERIFY FAIL: title count changed, nothing written'); process.exit(2); }
idx.titles = out;
idx.at = Date.now();
fs.writeFileSync(p, JSON.stringify(idx));
console.log(`cat_fix_poster: fixed ${fixed}, missing ${missing}, index rewritten (${out.length} titles)`);
