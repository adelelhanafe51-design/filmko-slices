// publish gate: a title that is NOT already live in /cat/index.json is added to the index only when it really plays:
// an http link answers 206, a stored key decrypts the first bytes (AES-256-CTR, HMAC "k|name"/"i|name") to a real MP4 (ftyp).
// Titles already live are never touched here (they are fixed in place by vkeys_from_key2). A failing new title stays out of
// the index (recorded in hidden_ftyp.json with the reason) and comes back by itself on the first run it passes.
// Fails open: if the live index cannot be read, nothing is gated.
import fs from 'node:fs'; import crypto from 'node:crypto';
const p = 'work/cat/index.json'; const idx = JSON.parse(fs.readFileSync(p, 'utf8')); const titles = idx.titles || [];
let live = null;
try { const r = await fetch('https://filmko-main.web.app/cat/index.json?x=' + Date.now(), { signal: AbortSignal.timeout(30000) }); if (r.ok) live = new Set((await r.json()).titles.map((t) => t.id)); } catch {}
if (!live || live.size < 50) { console.log('guard_ftyp: live index unreadable, gate skipped'); process.exit(0); }
const hm = (k, s) => crypto.createHmac('sha256', k).update(s).digest();
const dec = (m, name, b) => { try { const d = crypto.createDecipheriv('aes-256-ctr', hm(m, 'k|' + name), hm(m, 'i|' + name).subarray(0, 16)); return Buffer.concat([d.update(b), d.final()]).subarray(4, 8).toString() === 'ftyp'; } catch { return false; } };
const head = async (u) => { try { const r = await fetch(u, { headers: { Range: 'bytes=0-4095', 'User-Agent': 'curl/8' }, signal: AbortSignal.timeout(30000) }); return r.status === 206 || r.status === 200 ? Buffer.from(await r.arrayBuffer()) : null; } catch { return null; } };
async function playsFile(kid, ownId) {
  let j; try { j = JSON.parse(fs.readFileSync(`work/cat/k/${kid}.json`, 'utf8')); } catch { return 'no k file'; }
  let why = 'no http link';
  for (const [n, v] of Object.entries(j.vm || {})) {
    if (!n.includes('-')) continue;
    const u = (Array.isArray(v) ? v : [v]).find((x) => /^https?:/.test(x)); if (!u) continue;
    const name = n.replace(/\.flk$/, ''); const item = name.replace(/-\d+$/, '');
    if (item !== ownId) continue;   // the app plays the title's own files with the title's own key (vk.k); another work's file does not count
    const b = await head(u); if (!b) { why = 'link dead'; continue; }
    const kb = (j.vk && j.vk.k) || (j.vks && j.vks[item]) || null; if (!kb) { why = 'no key'; continue; }
    if (dec(Buffer.from(kb, 'base64'), name, b)) return 'ok';
    why = 'key does not decrypt';
  }
  return why;
}
async function titleOk(id) {
  if (fs.existsSync(`work/cat/k/${id}.json`)) { const r = await playsFile(id, id); if (r === 'ok') return r; if (!fs.existsSync('work/cat/k')) return r;
    const eps = fs.readdirSync('work/cat/k').filter((f) => f.startsWith(id + 's') && f.endsWith('.json')).slice(0, 3);
    for (const f of eps) { const e = await playsFile(f.slice(0, -5), f.slice(0, -5)); if (e === 'ok') return 'ok'; }
    return r; }
  const eps = fs.existsSync('work/cat/k') ? fs.readdirSync('work/cat/k').filter((f) => f.startsWith(id + 's') && f.endsWith('.json')).slice(0, 3) : [];
  for (const f of eps) { const e = await playsFile(f.slice(0, -5), f.slice(0, -5)); if (e === 'ok') return 'ok'; }
  return eps.length ? 'episodes do not play' : 'no k file';
}
const _force = new Set((process.env.GATE_FORCE || '').split(',').filter(Boolean));   // test hook: treat these ids as new
const fresh = titles.filter((t) => !live.has(t.id) || _force.has(t.id));
const out = []; const gated = {};
for (let i = 0; i < fresh.length; i += 6) {
  const ch = fresh.slice(i, i + 6); const r = await Promise.all(ch.map((t) => titleOk(t.id)));
  ch.forEach((t, j) => { if (r[j] === 'ok') out.push(t.id); else gated[t.id] = r[j]; });
}
const bad = new Set(Object.keys(gated));
if (bad.size) { idx.titles = titles.filter((t) => !bad.has(t.id)); idx.slides = (idx.slides || []).filter((s) => !bad.has(s)); idx.at = Date.now(); fs.writeFileSync(p, JSON.stringify(idx)); }
fs.writeFileSync('work/cat/hidden_ftyp.json', JSON.stringify({ gated, at: Date.now() }));
console.log(`guard_ftyp: titles=${titles.length} already_live=${titles.length - fresh.length} new=${fresh.length} passed=${out.length} held_back=${bad.size}`);
for (const [id, w] of Object.entries(gated)) console.log('  held', id, w);
