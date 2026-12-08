// download links: a live title whose dl<q> in the index is a flk:// ref (or missing) while its /cat/k vm has a working http mirror
// for that file gets dl<q> = that http url (same shape the good titles already have). Additive, only when the url answers 206.
import fs from 'node:fs';
const p = 'work/cat/index.json'; const idx = JSON.parse(fs.readFileSync(p, 'utf8'));
const ok = async (u) => { try { const r = await fetch(u, { headers: { Range: 'bytes=0-0', 'User-Agent': 'curl/8' }, signal: AbortSignal.timeout(25000) }); return r.status === 206 || r.status === 200; } catch { return false; } };
let fixed = 0, checked = 0;
for (const t of idx.titles || []) {
  const d = t.d || {}; let k = null;
  const plays = Object.keys(d).filter((x) => /^play\d+$/.test(x)); if (!plays.length) continue;
  const need = plays.map((x) => x.slice(4)).filter((q) => !(typeof d['dl' + q] === 'string' && /^https?:/.test(d['dl' + q])));
  if (!need.length) continue;
  try { k = JSON.parse(fs.readFileSync(`work/cat/k/${t.id}.json`, 'utf8')); } catch { continue; }
  for (const q of need) {
    const cand = Object.entries(k.vm || {}).filter(([n]) => n.replace('_', '-') === `${t.id}-${q}`).flatMap(([, v]) => (Array.isArray(v) ? v : [v])).filter((u) => /^https?:/.test(u));
    checked++;
    for (const u of cand) if (await ok(u)) { d['dl' + q] = u; fixed++; break; }
  }
  t.d = d;
}
if (fixed) { idx.at = Date.now(); fs.writeFileSync(p, JSON.stringify(idx)); }
console.log(`dl_http: checked=${checked} fixed=${fixed}`);
