// keyprobe: for each title id, test which candidate key (live vk.k / vks[item], or <item>.key2 from each repo's release) decrypts the live .flk to a real mp4 (ftyp). Prints verdicts only, never keys.
import fs from 'node:fs'; import crypto from 'node:crypto'; import { execFileSync } from 'node:child_process';
const REPOS = ['aaaaaaaaaaaaaana-tech/filmko-jobs','adelelhanafe51-design/filmko-pipeline','aaaaaaaaaaaaaana-tech/filmko-mirror'];
const SEAL = process.env.SEAL_KEY; const BASE = 'https://filmko-main.web.app/cat/';
const hm = (k, s) => crypto.createHmac('sha256', k).update(s).digest();
const jget = async (n) => { try { const r = await fetch(BASE + n + '?x=' + Date.now()); if (r.ok) return await r.json(); } catch {} return null; };
const bin = async (u, range) => { try { const r = await fetch(u, { headers: { 'User-Agent': 'curl/8', ...(range ? { Range: range } : {}) }, signal: AbortSignal.timeout(40000) }); if (r.ok || r.status === 206) return Buffer.from(await r.arrayBuffer()); } catch {} return null; };
const ftyp = (master, name, buf) => { const d = crypto.createDecipheriv('aes-256-ctr', hm(master, 'k|' + name), hm(master, 'i|' + name).subarray(0, 16)); return Buffer.concat([d.update(buf), d.final()]).subarray(4, 8).toString() === 'ftyp'; };
const unwrap = (buf) => { fs.writeFileSync('/tmp/k2.b64', buf); try { const t = execFileSync('openssl', ['enc','-d','-aes-256-cbc','-pbkdf2','-pass','env:SEAL_KEY','-base64','-A','-in','/tmp/k2.b64'], { env: { ...process.env, SEAL_KEY: SEAL } }).toString().trim(); return /^[0-9a-f]{64}$/i.test(t) ? Buffer.from(t, 'hex') : null; } catch { return null; } };
const out = {};
for (const id of process.argv.slice(2)) {
  const k = await jget('k/' + id + '.json'); if (!k) { console.log(id, 'no /cat/k'); continue; }
  const urls = {}; for (const [n, v] of Object.entries(k.vm || {})) { if (!/[_-]\d{3,4}$/.test(n)) continue; const u = (Array.isArray(v) ? v : [v]).find((x) => /^https?:/.test(x)); if (u) urls[n] = u; }
  for (const [name, u] of Object.entries(urls)) {
    const item = name.replace(/[_-]\d{3,4}$/, ''); const dname = (u.split('?')[0].split('/').pop() || name).replace(/\.flk$/i, ''); const head = await bin(u, 'bytes=0-4095'); if (!head) { console.log(id, name, 'LINK dead'); continue; }
    const cands = []; if (k.vks?.[item]) cands.push(['vks', Buffer.from(k.vks[item], 'base64')]); if (item === id && k.vk?.k) cands.push(['vk.k', Buffer.from(k.vk.k, 'base64')]);
    for (const r of REPOS) { const b = await bin(`https://github.com/${r}/releases/download/v-${item}/${item}.key2`); const m = b && unwrap(b); if (m) cands.push(['key2@' + r.split('/')[1], m]); }
    const res = cands.map(([l, m]) => l + '=' + (ftyp(m, name, head) ? 'MATCH' : 'no'));
    console.log(id, name, res.join(' ') || 'no candidate keys');
  }
}
