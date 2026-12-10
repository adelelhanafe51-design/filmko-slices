// tools/tmdb_meta_fill.mjs - TMDb first for story/cast/genre/poster, akwam fills the gaps.
// For every title we hold a name for (cat_meta_tmdb.json, cat_batch340.json, cat_seed_auto.json):
//   - with a tmdb id: ask TMDb directly.
//   - without one: search TMDb by name (+year) and take the best match whose title and year line up.
// Writes tools/cat_meta_tmdb2.json ({ "<titleId>": { tmdb, story, cast, genre, poster, year, rating } }).
// catalog_add merges it above cat_meta_akwam, so TMDb wins where it has a value and akwam keeps the rest.
// Cached: a title already carrying a story is not asked again. No Firestore. Needs TMDB_KEY.
import fs from 'node:fs';

const KEY = process.env.TMDB_KEY;
if (!KEY) { console.error('TMDB_KEY missing'); process.exit(1); }
const OUT = process.argv[2] || 'tools/cat_meta_tmdb2.json';
const read = (f) => { try { const d = JSON.parse(fs.readFileSync(f, 'utf8')); return Array.isArray(d) ? d : Object.values(d); } catch { return []; } };
const src = new Map();
for (const f of ['tools/cat_meta_tmdb.json', 'tools/cat_batch340.json', 'tools/cat_seed_auto.json', 'tools/cat_seed.json']) {
  for (const t of read(f)) {
    if (!t || !t.id) continue;
    const cur = src.get(t.id) || {};
    for (const k of ['name', 'year', 'type', 'section', 'tmdb']) if (t[k] !== undefined && t[k] !== '') cur[k] = t[k];
    src.set(t.id, cur);
  }
}
// سجلات النشر في catadd/ فيها عنوان كل عمل قابل للنشر — بنضمها عشان التغطية تبقى على كل الفهرس
try {
  for (const f of fs.readdirSync('catadd')) {
    if (!f.endsWith('.json')) continue;
    try {
      const r = JSON.parse(fs.readFileSync('catadd/' + f, 'utf8'));
      const id = r.id || String(r.doc || '').split('/').pop();
      if (!id) continue;
      const cur = src.get(id) || {};
      if (!cur.name && r.title && String(r.title) !== id) cur.name = r.title;
      src.set(id, cur);
    } catch {}
  }
} catch {}
const prev = (() => { try { return JSON.parse(fs.readFileSync(OUT, 'utf8')); } catch { return {}; } })();
const out = { ...prev };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const norm = (x) => String(x || '').toLowerCase().normalize('NFKD').replace(/[\u064B-\u0652\u0640]/g, '').replace(/[^0-9a-z\u0621-\u064A]+/g, ' ').replace(/\s+/g, ' ').trim();
const ar = /[\u0621-\u064A]/;

async function jget(url) {
  for (let a = 1; a <= 3; a++) {
    try {
      const r = await fetch(url, { signal: AbortSignal.timeout(20000) });
      if (r.status === 429) { await sleep(1500 * a); continue; }
      if (!r.ok) return null;
      return await r.json();
    } catch { await sleep(700 * a); }
  }
  return null;
}

function pick(res, name, year) {
  const want = norm(name), wy = Number(year) || 0;
  let best = null, bestScore = -1;
  for (const r of (res.results || []).slice(0, 8)) {
    const t = norm(r.title || r.name || r.original_title || r.original_name);
    const ry = Number(String(r.release_date || r.first_air_date || '').slice(0, 4)) || 0;
    let sc = 0;
    if (t === want) sc += 3; else if (t && (t.includes(want) || want.includes(t))) sc += 1;
    if (wy && ry) sc += Math.abs(ry - wy) === 0 ? 2 : Math.abs(ry - wy) <= 1 ? 1 : -2;
    if (sc > bestScore) { bestScore = sc; best = r; }
  }
  return bestScore >= 3 ? best : null; // لازم تطابق اسم، أو اسم + سنة
}

async function fill(t) {
  const id = String(t.tmdb || '').trim();
  const kind = (t.type === 'series' || String(t.section || '').endsWith('series')) ? 'tv' : 'movie';
  let tmdb = /^\d+$/.test(id) ? id : '';
  if (!tmdb) {
    if (!t.name) return null;
    const q = encodeURIComponent(t.name);
    const yr = /^\d{4}$/.test(String(t.year || '')) ? `&year=${t.year}` : '';
    let found = await jget(`https://api.themoviedb.org/3/search/${kind}?api_key=${KEY}&language=ar&query=${q}${yr}`);
    let hit = found && pick(found, t.name, t.year);
    if (!hit && kind === 'movie') { // مسلسل متسجل فيلم أو العكس
      found = await jget(`https://api.themoviedb.org/3/search/tv?api_key=${KEY}&language=ar&query=${q}${yr}`);
      hit = found && pick(found, t.name, t.year);
    }
    if (!hit) return null;
    tmdb = String(hit.id);
  }
  const j = await jget(`https://api.themoviedb.org/3/${kind}/${tmdb}?api_key=${KEY}&language=ar&append_to_response=credits`);
  if (!j) return null;
  const m = { tmdb };
  const story = String(j.overview || '').trim();
  if (story) m.story = story.slice(0, 1200);
  const cast = ((j.credits && j.credits.cast) || []).slice(0, 10).map((c) => c.name).filter(Boolean);
  if (cast.length) m.cast = cast.join('، ');
  const g = (j.genres || []).map((x) => x.name).filter(Boolean);
  if (g.length) m.genre = g.join('، ');
  if (j.poster_path) m.poster = `https://image.tmdb.org/t/p/w500${j.poster_path}`;
  const d = String(j.release_date || j.first_air_date || '');
  if (/^\d{4}/.test(d)) m.year = d.slice(0, 4);
  if (typeof j.vote_average === 'number' && j.vote_average > 0) m.rating = Number(j.vote_average.toFixed(1));
  return m;
}

// العناوين اللايف اللي ملهاش اسم في أي بذرة ولا سجل نشر: نفك الـ_c من الفهرس المنشور بمفتاح الختم
// ونضيف اسمها، وإلا البحث في TMDb مش بيشوفها خالص وتفضل من غير قصة/ممثلين.
try {
  const SEAL = process.env.SEAL_KEY || '';
  if (SEAL) {
    const { sealDec } = await import('./fs.mjs');
    const site = process.env.SITE || 'filmko-main';
    const r = await fetch(`https://${site}.web.app/cat/index.json?x=${Date.now()}`, { headers: { 'Cache-Control': 'no-cache' } });
    if (r.ok) {
      const idx = await r.json();
      let added = 0;
      for (const t of idx.titles || []) {
        const id = String((t && t.id) || '');
        if (!id) continue;
        const cur = src.get(id) || {};
        if (cur.name && cur.tmdb) continue;
        let m = {};
        try { m = sealDec(SEAL, id, (t.d && t.d._c) || ''); } catch { continue; }
        const nm = String(m.name || '').trim();
        if (!cur.name && nm && nm !== id) { cur.name = nm; added++; }
        if (!cur.year && m.year) cur.year = m.year;
        if (!cur.type && m.type) cur.type = m.type;
        if (!cur.section && m.section) cur.section = m.section;
        if (!cur.tmdb && m.tmdb) cur.tmdb = m.tmdb;
        if (nm || m.tmdb) src.set(id, cur);
      }
      console.log(`tmdb_fill: live index names added=${added}`);
    }
  }
} catch (e) { console.log('tmdb_fill: live index skipped: ' + String((e && e.message) || e)); }
const queue = [...src.entries()].filter(([id, t]) => t.name || t.tmdb);
let i = 0, done = 0, failed = 0;
async function worker() {
  while (i < queue.length) {
    const [id, t] = queue[i++];
    if (out[id] && out[id].story && out[id].cast) { continue; }
    const m = await fill(t);
    if (!m) { failed++; continue; }
    out[id] = { ...(out[id] || {}), ...m };
    done++;
    if (done % 50 === 0) { console.log(`tmdb: filled ${done} (${i}/${queue.length})`); fs.writeFileSync(OUT, JSON.stringify(out)); }
  }
}
await Promise.all(Array.from({ length: 8 }, worker));
fs.writeFileSync(OUT, JSON.stringify(out));
const vals = Object.values(out);
console.log(`tmdb_fill: filled=${done} failed=${failed} total=${vals.length} with_story=${vals.filter((v) => v.story).length} with_cast=${vals.filter((v) => v.cast).length} with_poster=${vals.filter((v) => v.poster).length}`);
