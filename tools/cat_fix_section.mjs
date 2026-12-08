// tools/cat_fix_section.mjs - correct the section of titles in the static index.
// Pass 1 (SECTION_BY_SCRIPT=1): the section follows the title's own script - Arabic name -> ar_*,
//   anything else -> fo_* - keeping the movie/series half it already had. This is what stops English
//   films from sitting under "أفلام عربية".
// Pass 2: the curated map in tools/cat_sections_fix.json ({ "<titleId>": "<ar_movie|fo_movie|ar_series|fo_series>" })
//   overrides pass 1 for the ids it names.
// Only the sealed section/type fields are touched; every entry that was not changed must stay byte-identical,
// otherwise nothing is written. No Firestore read, no delete.
import fs from 'node:fs';
import { sealEnc, sealDec } from './fs.mjs';

const KEY = process.env.SEAL_KEY;
if (!KEY) { console.error('SEAL_KEY missing'); process.exit(1); }
const MAPF = process.argv[2] || 'tools/cat_sections_fix.json';
const BY_SCRIPT = process.env.SECTION_BY_SCRIPT === '1';
const OK = ['ar_movie', 'fo_movie', 'ar_series', 'fo_series'];
let map = {};
try { map = JSON.parse(fs.readFileSync(MAPF, 'utf8')); } catch { console.log('no ' + MAPF + ': map pass skipped'); }
const p = 'work/cat/index.json';
if (!fs.existsSync(p)) { console.log('cat_fix_section: no build in this run (work/cat/index.json missing) - nothing to patch'); process.exit(0); }
const idx = JSON.parse(fs.readFileSync(p, 'utf8'));
const before = JSON.stringify(idx.titles);
const AR = /[\u0621-\u064A]/;
const changed = new Set();
const out = [];
let fixed = 0, byScript = 0, missing = 0;
for (const t of idx.titles || []) {
  let m = {};
  try { m = sealDec(KEY, t.id, t.d?._c || ''); } catch { console.log('section fix: cannot decode', t.id, '- left as is'); out.push(t); continue; }
  const have = String(m.section || '');
  let want = '';
  if (BY_SCRIPT) {
    const kind = (have.endsWith('series') || m.type === 'series') ? 'series' : 'movie';
    want = (AR.test(String(m.name || '')) ? 'ar_' : 'fo_') + kind;
    if (have === want) want = '';
  }
  const mapped = map[t.id];
  if (mapped && OK.includes(mapped) && mapped !== (want || have)) want = mapped;
  if (!want || want === have) { out.push(t); continue; }
  m.section = want;
  m.type = want.endsWith('series') ? 'series' : 'movie';
  delete m.published;
  out.push({ ...t, d: { ...t.d, _c: sealEnc(KEY, t.id, m) } });
  changed.add(t.id);
  fixed++;
  if (!mapped) byScript++;
  console.log('section fixed', t.id, have || '(none)', '->', want, '|', m.name || '');
}
for (const id of Object.keys(map)) if (!out.some((t) => t.id === id)) { missing++; console.log('section fix: id not in the index', id); }
if (!fixed) { console.log(`cat_fix_section: fixed 0, missing ${missing}, index unchanged`); process.exit(0); }
const untouchedBefore = JSON.parse(before).filter((t) => !changed.has(t.id)).map((t) => JSON.stringify(t));
const untouchedAfter = out.filter((t) => !changed.has(t.id)).map((t) => JSON.stringify(t));
if (JSON.stringify(untouchedBefore) !== JSON.stringify(untouchedAfter)) { console.error('VERIFY FAIL: an entry that was not changed moved, nothing written'); process.exit(2); }
if (out.length !== JSON.parse(before).length) { console.error('VERIFY FAIL: title count changed, nothing written'); process.exit(2); }
idx.titles = out;
idx.at = Date.now();
fs.writeFileSync(p, JSON.stringify(idx));
console.log(`cat_fix_section: fixed ${fixed} (by script ${byScript}), missing ${missing}, index rewritten (${out.length} titles)`);
