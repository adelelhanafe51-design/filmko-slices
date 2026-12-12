// tools/cat_meta_fill.mjs - يبني tools/cat_meta_tmdb.json: ميتاداتا كل عنوان بترتيب المصادر اللي المستخدم حدده.
// الترتيب: TMDb الأول (اسم عربي + إنجليزي + سنة + بوستر + نوع)، ولو مش موجود في TMDb يبقى المصدر الأساسي (page/src).
// كل عنوان بيتسجل معاه مصدره في metaSrc: "tmdb" أو "source". من غير أي فايرستور.
// الاستخدام: node tools/cat_meta_fill.mjs [--limit N] [--write]
import fs from 'node:fs';
const K = process.env.TMDB_KEY || '';
const OUT = 'tools/cat_meta_tmdb.json';
const args = process.argv.slice(2);
const LIMIT = Number((args.find((a) => a.startsWith('--limit')) || '').split('=')[1] || 0) || (args.includes('--limit') ? Number(args[args.indexOf('--limit') + 1] || 0) : 0);
const WRITE = args.includes('--write');
const seed = (f) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return []; } };
const auto = seed('tools/cat_seed_auto.json'), base = seed('tools/cat_seed.json');
const byId = new Map();
for (const t of [...auto, ...base]) if (t && t.id) byId.set(t.id, Object.assign({}, byId.get(t.id) || {}, t));
let prev = {};
try { prev = JSON.parse(fs.readFileSync(OUT, 'utf8')); } catch { prev = {}; }
const norm = (s) => String(s || '').toLowerCase().replace(/[^a-z0-9\u0600-\u06ff]+/g, ' ').trim();
const tmdb = async (path) => {
  const u = new URL('https://api.themoviedb.org/3' + path);
  u.searchParams.set('api_key', K);
  const r = await fetch(u);
  if (!r.ok) return { __err: r.status };
  return r.json();
};
const out = Object.assign({}, prev);
let hit = 0, miss = 0, kept = 0, n = 0;
const ids = [...byId.keys()];
for (const id of ids) {
  if (LIMIT && n >= LIMIT) break;
  const t = byId.get(id);
  const badEn = out[id] && out[id].nameEn && !/[A-Za-z]/.test(out[id].nameEn);
  if (out[id] && out[id].metaSrc === 'tmdb' && out[id].tmdb && !badEn) { kept++; continue; }
  n++;
  const isTv = t.type === 'series' || t.section === 'ar_series';
  const kind = isTv ? 'tv' : 'movie';
  let best = null;
  if (t.tmdb) {
    const d = await tmdb(`/${kind}/${t.tmdb}?language=ar`);
    if (d && !d.__err) best = { id: d.id, ar: d.name || d.title || '', en: d.original_name || d.original_title || '', date: d.first_air_date || d.release_date || '', poster: d.poster_path || '' };
  }
  if (!best && t.name) {
    for (const q of [t.name, t.tmdbName].filter(Boolean)) {
      const s = await tmdb(`/search/${kind}?language=ar&query=${encodeURIComponent(q)}`);
      const r0 = (s && s.results && s.results[0]) || null;
      if (r0) { best = { id: r0.id, ar: r0.name || r0.title || '', en: r0.original_name || r0.original_title || '', date: r0.first_air_date || r0.release_date || '', poster: r0.poster_path || '' }; break; }
    }
  }
  if (best && best.id) {
    // الاسم الإنجليزي لازم ييجي من en-US؛ original_name في بحث عربي بيرجع الاسم العربي نفسه
    let enName = '';
    const en = await tmdb(`/${kind}/${best.id}?language=en-US`);
    if (en && !en.__err) enName = en.name || en.title || '';
    if (!/[A-Za-z]/.test(enName)) enName = '';
    out[id] = {
      id, type: isTv ? 'series' : 'movie', section: t.section || (isTv ? 'ar_series' : 'ar_movie'),
      name: best.ar || t.name || '', nameEn: enName, originalName: best.en || '', year: (best.date || '').slice(0, 4) || t.year || '',
      poster: best.poster ? 'https://image.tmdb.org/t/p/w500' + best.poster : (t.poster || ''),
      tmdb: best.id, metaSrc: 'tmdb',
    };
    hit++;
  } else {
    out[id] = {
      id, type: isTv ? 'series' : 'movie', section: t.section || (isTv ? 'ar_series' : 'ar_movie'),
      name: t.name || '', nameEn: '', year: t.year || '', poster: t.poster || '', tmdb: t.tmdb || 0,
      src: t.src || '', page: t.page || '', metaSrc: 'source',
    };
    miss++;
  }
}
const vals = Object.values(out);
const tmdbN = vals.filter((v) => v.metaSrc === 'tmdb').length;
const srcN = vals.filter((v) => v.metaSrc === 'source').length;
console.log(`ids ${ids.length} processed ${n} kept ${kept} tmdb ${hit} source ${miss} | file: tmdb ${tmdbN} source ${srcN}`);
if (WRITE) { fs.writeFileSync(OUT, JSON.stringify(out, null, 0)); console.log('wrote ' + OUT + ' entries ' + vals.length); }
