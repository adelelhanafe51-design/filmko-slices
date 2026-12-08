// يكمّل مفاتيح الفيديو في /cat/k من ملفات <item>.key2 اللي في releases v-<item> — بدون فايرستور.
// المفتاح: <item>.key2 = AES-256-CBC(base64) للـ32 بايت الخام، ملفوفة بـSEAL_KEY (pbkdf2).
// بيفك أوفلاين بـopenssl، وبيحط base64(32) في vks[item] لكل عنصر ناقص (مش للعنوان بس).
import fs from 'node:fs';
import { execFileSync } from 'node:child_process';

const REPOS = (process.env.KEY_REPOS || 'aaaaaaaaaaaaaana-tech/filmko-jobs,adelelhanafe51-design/filmko-pipeline').split(',');
const KEY = process.env.SEAL_KEY;
const SITE = process.env.SITE || 'filmko-main';
const BASE = `https://${SITE}.web.app/cat/`;
if (!KEY) { console.error('vkeys2: SEAL_KEY missing'); process.exit(1); }
const idx = JSON.parse(fs.readFileSync('work/cat/index.json', 'utf8'));

const getJson = async (n) => { try { const r = await fetch(BASE + n + '?x=' + Date.now(), { headers: { 'Cache-Control': 'no-cache' } }); if (r.ok) return await r.json(); } catch {} return null; };
const getBin = async (u) => {
  try { const r = await fetch(u, { headers: { 'User-Agent': 'curl/8' }, signal: AbortSignal.timeout(30000) }); if (r.ok) return Buffer.from(await r.arrayBuffer()); } catch {}
  return null;
};

function unwrap(buf) {
  const p = '/tmp/k2.b64';
  fs.writeFileSync(p, buf);
  try {
    const out = execFileSync('openssl', ['enc', '-d', '-aes-256-cbc', '-pbkdf2', '-pass', 'env:SEAL_KEY', '-base64', '-A', '-in', p], { env: { ...process.env, SEAL_KEY: KEY }, maxBuffer: 1 << 20 });
    // publish_ext بيكتب المفتاح hex 64 حرف (32 بايت) — مش 32 بايت خام. ده اللي كان بيخلي كل مفتاح يفشل.
    const txt = out.toString('utf8').trim();
    if (/^[0-9a-fA-F]{64}$/.test(txt)) return Buffer.from(txt, 'hex').toString('base64');
    if (out.length === 32) return out.toString('base64');
    if (/^[A-Za-z0-9+/]{43}=?$/.test(txt)) return txt.replace(/=+$/, '') + '=';
    return null;
  } catch { return null; }
}

let items = 0, have = 0, added = 0, missing = 0, files = 0, vkFilled = 0;
for (const t of idx.titles || []) {
  const id = t.id;
  let k = null;
  const p = `work/cat/k/${id}.json`;
  if (fs.existsSync(p)) { try { k = JSON.parse(fs.readFileSync(p, 'utf8')); } catch {} }
  if (!k) k = await getJson(`k/${id}.json`);
  if (!k || !k.vm) continue;
  const vks = k.vks || {};
  const ids = [...new Set(Object.keys(k.vm).map((x) => x.replace('_', '-').replace(/-\d{3,4}$/, '')))];
  let changed = false;
  for (const it of ids) {
    items++;
    if (vks[it]) { have++; continue; }
    let key = null;
    for (const repo of REPOS) {
      const b = await getBin(`https://github.com/${repo}/releases/download/v-${it}/${it}.key2`);
      if (b) { key = unwrap(b); if (key) break; }
    }
    if (key) {
      vks[it] = key; added++; changed = true;
      // التطبيق بيقرا vk.k للعنوان نفسه — لو العنصر هو العنوان املاه كمان
      if (it === id && !(k.vk && String(k.vk.k || '').trim())) { k.vk = { ...(k.vk || {}), k: key, at: Date.now() }; vkFilled++; }
    } else missing++;
  }
  if (changed) {
    k.vks = vks;
    fs.mkdirSync('work/cat/k', { recursive: true });
    fs.writeFileSync(p, JSON.stringify(k));
    files++;
  }
}
console.log(`vkeys2: items=${items} already=${have} added=${added} still_missing=${missing} files_written=${files} vk_filled=${vkFilled} complete_pct=${items ? ((have + added) / items * 100).toFixed(1) : 0}`);

// ---- verify pass: a stored key that does not decrypt the live .flk to a real mp4 is replaced by the <item>.key2 that does ----
// (the app derives per-file key/iv from the master key by HMAC "k|name"/"i|name", AES-256-CTR; wrong master = noise, the title looks live but never plays)
import crypto from 'node:crypto';
const VREPOS = [...REPOS, 'aaaaaaaaaaaaaana-tech/filmko-mirror'];
const hmv = (k, x) => crypto.createHmac('sha256', k).update(x).digest();
const okKey = (master, name, buf) => { try { const d = crypto.createDecipheriv('aes-256-ctr', hmv(master, 'k|' + name), hmv(master, 'i|' + name).subarray(0, 16)); return Buffer.concat([d.update(buf), d.final()]).subarray(4, 8).toString() === 'ftyp'; } catch { return false; } };
const head4k = async (u) => { try { const r = await fetch(u, { headers: { 'User-Agent': 'curl/8', Range: 'bytes=0-4095' }, signal: AbortSignal.timeout(30000) }); if (r.ok || r.status === 206) return Buffer.from(await r.arrayBuffer()); } catch {} return null; };
let vChecked = 0, vOk = 0, vFixed = 0, vNoKey = 0, vLink = 0;
async function verifyTitle(t) {
  const id = t.id; const p = `work/cat/k/${id}.json`;
  let k = null; try { k = JSON.parse(fs.readFileSync(p, 'utf8')); } catch {}
  if (!k || !k.vm) return;
  const seen = new Map();
  for (const [n, v] of Object.entries(k.vm)) {
    if (!/[_-]\d{3,4}$/.test(n)) continue;
    const u = (Array.isArray(v) ? v : [v]).find((x) => /^https?:/.test(x));
    if (u) {
      const item = n.replace(/[_-]\d{3,4}$/, '');
      // اسم فك التشفير هو اسم الملف الفعلي مش اسم المفتاح في vm
      const dn = (u.split('?')[0].split('/').pop() || n).replace(/\.flk$/i, '');
      if (!seen.has(item)) seen.set(item, [dn, u]);
    }
  }
  let changed = false;
  for (const [item, [name, u]] of seen) {
    vChecked++;
    const head = await head4k(u); if (!head) { vLink++; continue; }
    const cur = [];
    if (k.vks && k.vks[item]) cur.push(Buffer.from(k.vks[item], 'base64'));
    if (item === id && k.vk && k.vk.k) cur.push(Buffer.from(k.vk.k, 'base64'));
    const vkOk = item !== id || (k.vk && k.vk.k && okKey(Buffer.from(k.vk.k, 'base64'), name, head));
    const vksOk = k.vks && k.vks[item] && okKey(Buffer.from(k.vks[item], 'base64'), name, head);
    if (vkOk && (vksOk || item === id)) { vOk++; continue; }
    // pick a key that really decrypts: first any stored one, then key2 from every repo
    let good = cur.find((m) => okKey(m, name, head)) || null;
    if (!good) for (const repo of VREPOS) { const b = await getBin(`https://github.com/${repo}/releases/download/v-${item}/${item}.key2`); if (!b) continue; const m = unwrap(b); if (m) { const kb = Buffer.from(m, 'base64'); if (okKey(kb, name, head)) { good = kb; break; } } }
    if (!good) { vNoKey++; continue; }
    const b64 = good.toString('base64');
    k.vks = { ...(k.vks || {}), [item]: b64 };
    if (item === id) k.vk = { ...(k.vk || {}), k: b64, at: Date.now() };
    changed = true; vFixed++;
  }
  if (changed) { fs.writeFileSync(p, JSON.stringify(k)); }
}
{
  const q = [...(idx.titles || [])]; const workers = Array.from({ length: 8 }, async () => { for (let t; (t = q.shift());) { try { await verifyTitle(t); } catch (e) { console.error('vkeys2 verify', t.id, String(e).slice(0, 80)); } } });
  await Promise.all(workers);
  console.log(`vkeys2-verify: items=${vChecked} ok=${vOk} fixed=${vFixed} no_matching_key=${vNoKey} link_dead=${vLink}`);
}
