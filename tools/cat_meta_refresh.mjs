// tools/cat_meta_refresh.mjs - meta refresh: يضيف ميتاداتا TMDb للعناوين الموجودة في الفهرس الحي.
// قواعد صارمة: مفيش تغيير في id ولا اللينكات ولا الحلقات. بنملا الحقول الناقصة بس، ولو الحقل موجود
// عندنا (اسم عربي/بوستر/سنة) بيفضل زي ما هو. المصدر: tools/cat_meta_tmdb.json (TMDb أولاً، ثم source).
// الاستخدام: node tools/cat_meta_refresh.mjs --ids=ak1,ak2   أو  --limit=5   أو  --all
import crypto from 'node:crypto';
import fs from 'node:fs';
const BASE = process.env.SITE_URL || 'https://filmko-main.web.app';
const KEY = Buffer.from(process.env.SEAL_KEY || '', 'base64');
const OUT = 'work/cat/index.json';
const args = process.argv.slice(2);
const arg = (n) => { const a = args.find((x) => x.startsWith('--' + n + '=')); return a ? a.split('=').slice(1).join('=') : ''; };
const IDS = (arg('ids') || '').split(',').map((s) => s.trim()).filter(Boolean);
const LIMIT = Number(arg('limit') || 0);
const ALL = args.includes('--all');
const SEED = (() => { try { return JSON.parse(fs.readFileSync('tools/cat_meta_tmdb.json', 'utf8')); } catch { return {}; } })();
function unseal(id, c) {
  try {
    const p = String(c).split('.');
    if (p.length < 3 || p[0] !== '1') return null;
    const raw = Buffer.from(p[2].replace(/-/g, '+').replace(/_/g, '/'), 'base64');
    const iv = raw.subarray(0, 12), ct = raw.subarray(12);
    const d = crypto.createDecipheriv('aes-256-gcm', KEY, iv);
    d.setAAD(Buffer.from(id, 'utf8'));
    d.setAuthTag(ct.subarray(ct.length - 16));
    return { plain: JSON.parse(Buffer.concat([d.update(ct.subarray(0, ct.length - 16)), d.final()]).toString('utf8')), mid: p[1] };
  } catch { return null; }
}
function seal(id, plain, mid) {
  const iv = crypto.randomBytes(12);
  const c = crypto.createCipheriv('aes-256-gcm', KEY, iv);
  c.setAAD(Buffer.from(id, 'utf8'));
  const ct = Buffer.concat([c.update(JSON.stringify(plain), 'utf8'), c.final()]);
  const raw = Buffer.concat([iv, ct, c.getAuthTag()]);
  return '1.' + mid + '.' + raw.toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
const idx = await (await fetch(`${BASE}/cat/index.json?x=${Date.now()}`)).json();
if (!idx || !Array.isArray(idx.titles)) { console.error('live index unreadable: abort'); process.exit(1); }
let targets = idx.titles;
if (IDS.length) targets = targets.filter((t) => IDS.includes(t.id));
else if (LIMIT) targets = targets.slice(0, LIMIT);
else if (!ALL) targets = targets.slice(0, 5);
let changed = 0;
for (const t of targets) {
  const s = SEED[t.id];
  if (!s || !t.d || !t.d._c) { console.log(`${t.id}: no seed or no sealed _c, skipped`); continue; }
  const u = unseal(t.id, t.d._c);
  if (!u) { console.log(`${t.id}: unseal failed, skipped`); continue; }
  const p = u.plain, before = { name: p.name, nameEn: p.nameEn, year: p.year, poster: p.poster ? 'yes' : '', tmdb: p.tmdb || 0 };
  const added = [];
  const fill = (k, v) => { if (v && (p[k] === undefined || p[k] === '' || p[k] === 0 || p[k] === null)) { p[k] = v; added.push(k); } };
  if (!p.name || p.name === t.id) { if (s.name && s.name !== t.id) { p.name = s.name; added.push('name'); } }
  fill('nameEn', s.nameEn);
  fill('year', s.year);
  fill('poster', s.poster);
  fill('tmdb', s.tmdb);
  if (s.metaSrc) p.metaSrc = s.metaSrc;
  // الاسم الإنجليزي لازم يكون لاتيني فعلاً: لو اتكتب عربي قبل كده والسيد مافيهوش إنجليزي، نشيله
  if (p.nameEn && !/[A-Za-z]/.test(p.nameEn) && !s.nameEn) { delete p.nameEn; added.push('nameEn-cleared'); }
  if (!added.length) { console.log(`${t.id}: nothing to add (name="${p.name}" year=${p.year} poster=${p.poster ? 'yes' : 'no'} tmdb=${p.tmdb || 0})`); continue; }
  t.d._c = seal(t.id, p, u.mid);
  changed++;
  console.log(`${t.id}: BEFORE name="${before.name}" nameEn="${before.nameEn || ''}" year="${before.year || ''}" poster=${before.poster || 'no'} tmdb=${before.tmdb} -> AFTER added ${added.join(',')} name="${p.name}" nameEn="${p.nameEn || ''}" year="${p.year || ''}" poster=${p.poster ? 'yes' : 'no'} tmdb=${p.tmdb || 0} (links untouched: ${Object.keys(t.d).filter((k) => /^(play|dl)\d+$|^main$/.test(k)).length} kept)`);
}
console.log(`titles in index ${idx.titles.length}, refreshed ${changed}`);
if (!changed) process.exit(0);
fs.mkdirSync('work/cat', { recursive: true });
fs.writeFileSync(OUT, JSON.stringify(idx));
console.log('wrote ' + OUT);
if (process.env.NO_DEPLOY !== '1') {
  const { execSync } = await import('node:child_process');
  execSync('python3 tools/catalog_deploy.py', { stdio: 'inherit' });
}
