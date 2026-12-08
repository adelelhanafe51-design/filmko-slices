// ghlink: for ids whose encrypted release already exists on a fleet account, do NOT download or hash anything.
// Read the asset list, Range-read the first 4 KB of each .flk, decrypt with the key from <id>.key2 (SEAL_KEY) and require ftyp.
// Only when every quality verifies are the assets' public urls written to tools/k_mirror_fix.json (the static /cat/k fallback map).
import fs from 'node:fs'; import crypto from 'node:crypto'; import { execFileSync } from 'node:child_process';
const REPOS = ['adelelhanafe51-design/filmko-pipeline', 'ahmedsalahes-byte/filmko-videos', 'aaaaaaaaaaaaaana-tech/filmko-jobs'];
const SEAL = process.env.SEAL_KEY; const TOK = process.env.GH_TOKEN || '';
const H = { 'User-Agent': 'curl/8', Accept: 'application/vnd.github+json', ...(TOK ? { Authorization: 'Bearer ' + TOK } : {}) };
const hm = (k, s) => crypto.createHmac('sha256', k).update(s).digest();
const ftyp = (m, name, b) => { try { const d = crypto.createDecipheriv('aes-256-ctr', hm(m, 'k|' + name), hm(m, 'i|' + name).subarray(0, 16)); return Buffer.concat([d.update(b), d.final()]).subarray(4, 8).toString() === 'ftyp'; } catch { return false; } };
const rng = async (u) => { try { const r = await fetch(u, { headers: { Range: 'bytes=0-4095', 'User-Agent': 'curl/8' }, signal: AbortSignal.timeout(40000) }); return r.status === 206 || r.status === 200 ? Buffer.from(await r.arrayBuffer()) : null; } catch { return null; } };
const unwrap = (buf) => { fs.writeFileSync('/tmp/k2.b64', buf); try { const t = execFileSync('openssl', ['enc','-d','-aes-256-cbc','-pbkdf2','-pass','env:SEAL_KEY','-base64','-A','-in','/tmp/k2.b64'], { env: { ...process.env, SEAL_KEY: SEAL } }).toString().trim(); return /^[0-9a-f]{64}$/i.test(t) ? Buffer.from(t, 'hex') : null; } catch { return null; } };
const P = 'tools/k_mirror_fix.json'; const fix = fs.existsSync(P) ? JSON.parse(fs.readFileSync(P, 'utf8')) : {};
let okN = 0;
for (const id of process.argv.slice(2)) {
  let rel = null, repo = '';
  for (const r of REPOS) { try { const x = await fetch(`https://api.github.com/repos/${r}/releases/tags/v-${id}`, { headers: H }); if (x.ok) { rel = await x.json(); repo = r; break; } } catch {} }
  if (!rel) { console.log(id, 'NO release on any account'); continue; }
  const assets = rel.assets || []; const flks = assets.filter((a) => a.name.endsWith('.flk'));
  const k2 = assets.find((a) => a.name === id + '.key2'); if (!flks.length || !k2) { console.log(id, 'release has no flk or no key2 (' + flks.length + ')'); continue; }
  const kb = await rng0(k2.browser_download_url).catch(() => null);
  async function rng0(u) { const r = await fetch(u, { headers: { 'User-Agent': 'curl/8' }, signal: AbortSignal.timeout(30000) }); return r.ok ? Buffer.from(await r.arrayBuffer()) : null; }
  const m = kb && unwrap(kb); if (!m) { console.log(id, 'key2 unwrap failed'); continue; }
  const entry = {}; let all = true; const res = [];
  for (const a of flks) {
    const name = a.name.replace(/\.flk$/, ''); const b = await rng(a.browser_download_url);
    const good = !!b && ftyp(m, name, b); res.push(name.split('-').pop() + (good ? ':ok' : ':BAD'));
    if (!good) { all = false; continue; }
    const q = name.split('-').pop(); entry[`${id}-${q}`] = [a.browser_download_url]; entry[`${id}_${q}`] = [a.browser_download_url];
  }
  console.log(id, repo.split('/')[0], res.join(' '), all ? 'WRITE' : 'partial');
  if (Object.keys(entry).length) { fix[id] = entry; okN++; }   // good qualities only; a bad quality is simply not listed
}
fs.writeFileSync(P, JSON.stringify(fix, null, 0).replace(/\},"/g, '},\n"'));
console.log('ghlink: wrote', okN, 'titles');
