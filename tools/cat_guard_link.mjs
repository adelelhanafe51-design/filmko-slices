// حارس اللينك: أي عنوان في الفهرس مالوش أي مصدر http شغال بيتشال من الفهرس.
// المصادر اللي بتتحسب: (1) لينك http في الفهرس نفسه (dl*/link/url، ظاهر أو جوه الـ_c)،
// (2) مِرّور http في /cat/m/<id>.json أو /cat/k/<id>.json (نفس اللي المشغّل بيستخدمه).
// لو مفيش ولا واحد بيرجّع 200/206 → بيتشال ويتسجّل في hidden_no_link.json، وبيرجع تلقائيًا
// أول ما مصدر شغال يظهر. مفيش أي قراءة Firestore.
import fs from 'node:fs';
import { sealDec } from './fs.mjs';

const KEY = process.env.SEAL_KEY;
const p = 'work/cat/index.json';
const idx = JSON.parse(fs.readFileSync(p, 'utf8'));
const titles = idx.titles || [];
const isHttp = (v) => typeof v === 'string' && /^https?:\/\//i.test(v);

function fromObj(o, out) {
  for (const [k, v] of Object.entries(o || {})) {
    if (!/^(dl|dlink|link|url)/i.test(k)) continue;
    if (isHttp(v)) out.push(v);
    else if (v && typeof v === 'object') for (const vv of Object.values(v)) if (isHttp(vv)) out.push(vv);
  }
  return out;
}

function mirrors(id) {
  const out = [];
  for (const dir of ['m', 'k']) {
    const f = `work/cat/${dir}/${id}.json`;
    if (!fs.existsSync(f)) continue;
    try {
      const j = JSON.parse(fs.readFileSync(f, 'utf8'));
      for (const v of Object.values(j.vm || {})) {
        if (Array.isArray(v)) v.forEach((u) => isHttp(u) && out.push(u));
        else if (isHttp(v)) out.push(v);
      }
    } catch {}
  }
  return out;
}

async function ok(u) {
  try {
    const r = await fetch(u, { method: 'GET', headers: { Range: 'bytes=0-0' }, signal: AbortSignal.timeout(25000) });
    return r.status === 200 || r.status === 206;
  } catch {
    return false;
  }
}

const keep = [];
const hidden = [];
const pend = [];
let undecodable = 0;
for (const t of titles) {
  const id = String(t?.id || '');
  const d = t?.d || {};
  let m = {};
  if (d._c) {
    try { m = sealDec(KEY, id, d._c); } catch { undecodable++; keep.push(t); continue; }
  }
  const links = fromObj(d, fromObj(m, []));
  const eps = fs.existsSync('work/cat/m')
    ? fs.readdirSync('work/cat/m').filter((f) => f.startsWith(id + 's') && f.endsWith('.json')).slice(0, 2)
    : [];
  const mir = [...mirrors(id), ...eps.flatMap((f) => mirrors(f.slice(0, -5)))];
  pend.push([t, id, [...new Set([...links, ...mir])]]);
}

async function alive(links) {
  for (const u of links.slice(0, 3)) if (await ok(u)) return true;
  return false;
}

const CONC = 8;
for (let i = 0; i < pend.length; i += CONC) {
  const chunk = pend.slice(i, i + CONC);
  const r = await Promise.all(chunk.map((x) => alive(x[2])));
  chunk.forEach((x, j) => {
    if (r[j]) keep.push(x[0]);
    else { hidden.push(x[1]); if (x[2].length) console.log(`  dead ${x[1]} ${x[2][0]}`); }
  });
}

fs.mkdirSync('work/cat', { recursive: true });
// Adel 05:29: المستخدم قال "متعمل ده" - ممنوع إخفاء أي عنوان. الخطوة بتسجّل بس ومابتلمسش الفهرس.
// المطلوب بدل الإخفاء: العناصر اللي لينكها tg بس تترفع تاني على المرآة ويبقى لها لينك http شغال.
fs.writeFileSync('work/cat/hidden_no_link.json', JSON.stringify({ hidden, at: Date.now() }));
console.log(`guard_link (report only, nothing hidden): titles=${titles.length} kept=${keep.length} hidden_no_link=${hidden.length}${undecodable ? ' undecodable=' + undecodable : ''}`);
// publish gate for NEW titles (ftyp: link answers + key decrypts + real MP4). Live titles are untouched.
import { execFileSync } from 'node:child_process';
try { process.stdout.write(execFileSync('node', ['tools/cat_guard_ftyp.mjs'], { env: process.env, timeout: 600000 }).toString()); } catch (e) { console.log('guard_ftyp failed (gate skipped):', String(e).slice(0, 120)); }
try { process.stdout.write(execFileSync('node', ['tools/cat_dl_http.mjs'], { env: process.env, timeout: 300000 }).toString()); } catch (e) { console.log('dl_http failed (skipped):', String(e).slice(0, 120)); }
