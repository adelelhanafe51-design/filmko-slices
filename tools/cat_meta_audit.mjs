// tools/cat_meta_audit.mjs - read-only: for every title in the live static catalog, print what metadata exists
// (name/nameEn/year/poster/type/tmdb) and, when the key works, the top TMDb candidate for a name that is missing.
// No Firestore. Never prints the key.
import crypto from 'node:crypto';
const BASE = process.env.SITE_URL || 'https://filmko-main.web.app';
const KEY = Buffer.from(process.env.SEAL_KEY || '', 'base64');
const TK = process.env.TMDB_KEY || '';
function open(id, c) {
  try {
    const p = String(c).split('.');
    if (p.length < 3 || p[0] !== '1') return null;
    const raw = Buffer.from(p[2].replace(/-/g, '+').replace(/_/g, '/'), 'base64');
    const iv = raw.subarray(0, 12), ct = raw.subarray(12);
    const d = crypto.createDecipheriv('aes-256-gcm', KEY, iv);
    d.setAAD(Buffer.from(id, 'utf8'));
    d.setAuthTag(ct.subarray(ct.length - 16));
    return JSON.parse(Buffer.concat([d.update(ct.subarray(0, ct.length - 16)), d.final()]).toString('utf8'));
  } catch { return null; }
}
const idx = await (await fetch(`${BASE}/cat/index.json?x=${Date.now()}`)).json();
const titles = idx.titles || [];
let ok = 0, noName = 0, noPoster = 0, noYear = 0, noTmdb = 0, unsealed = 0, hasE = 0, noE = 0;
const gaps = [];
for (const t of titles) {
  const inner = (t.d && t.d._c) ? open(t.id, t.d._c) : null;
  if (inner) unsealed++;
  const m = Object.assign({}, inner || {}, t.d || {});
  const name = m.name || '', poster = m.poster || '', year = m.year || '', tmdb = m.tmdb || '';
  const ef = await fetch(`${BASE}/cat/e/${t.id}.json?x=${Date.now()}`).then((r) => r.status === 200).catch(() => false);
  if (ef) hasE++; else noE++;
  if (name) ok++; else noName++;
  if (!poster) noPoster++;
  if (!year) noYear++;
  if (!tmdb) noTmdb++;
  const missing = [];
  if (!name) missing.push('name');
  if (!poster) missing.push('poster');
  if (!year) missing.push('year');
  if (!tmdb) missing.push('tmdb');
  if (missing.length) gaps.push({ id: t.id, type: m.type || '', name, missing, ef });
}
console.log(`titles ${titles.length} unsealed ${unsealed} with_name ${ok} no_name ${noName} no_poster ${noPoster} no_year ${noYear} no_tmdb ${noTmdb} with_cat_e ${hasE} without_cat_e ${noE}`);
const secCount = {};
for (const t of titles) {
  const inner = (t.d && t.d._c) ? open(t.id, t.d._c) : null;
  const m = Object.assign({}, inner || {}, t.d || {});
  const sec = m.section || '(none)';
  secCount[sec] = (secCount[sec] || 0) + 1;
}
console.log('sections: ' + Object.entries(secCount).sort((a, b) => b[1] - a[1]).map(([k, v]) => k + '=' + v).join(' '));
console.log('gaps: ' + gaps.length);
for (const g of gaps.slice(0, 40)) console.log(`  ${g.id} type=${g.type || '-'} name="${g.name}" missing=${g.missing.join(',')} cat_e=${g.ef ? 'yes' : 'no'}`);
if (TK) {
  const probe = await (await fetch(`https://api.themoviedb.org/3/search/tv?api_key=${TK}&language=en-US&query=${encodeURIComponent('النفس المطمئنة')}`)).json();
  console.log('tmdb_key: ' + (probe.status_code ? 'FAILED ' + probe.status_code + ' ' + (probe.status_message || '') : 'OK results=' + (probe.results || []).length +
    (probe.results && probe.results[0] ? ' top=' + probe.results[0].id + ' ' + (probe.results[0].name || probe.results[0].original_name) : '')));
} else console.log('tmdb_key: absent');
