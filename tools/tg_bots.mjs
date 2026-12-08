// tools/tg_bots.mjs - telegram upload targets taken from the admin app.
// Two stores are read and merged (no cap on the number of bots):
//   1) secrets/exttargets  - the older upload tab, sealed {"v":1,"rows":[{provider,name,cred,base,on}]}
//   2) secrets/poolrows    - "نظام برو → تيليجرام": one row per bot, sealed flat map
//                            "<ID>_KIND" / "<ID>_TOKEN" / "<ID>_CHAT" / "<ID>_ON" / "<ID>_NAME"
// Prints one line per chat in EXT_TARGETS shape:
//   telegram|<name>|<token,token,...>|<chat id>
// The adapter turns every token into its own 20-docs-a-minute bucket and upload stream, so adding a
// bot in the app adds a lane here with no secret edit and no code change. Every bot reads what it
// needs and uploads its share; a bot that is down simply stops taking parts and the rest carry them.
import { fsToken, fsClient, extRows, sealDec } from './fs.mjs';

const sa = process.env.FIREBASE_SA, key = process.env.SEAL_KEY;
if (!sa || !key) process.exit(0);

const byChat = new Map();   // chat -> { name, toks: [] }
const seen = new Set();     // token -> already added (no bot is counted twice)

function add(name, cred, chat) {
  const c = String(chat || '').trim();
  if (!c) return;
  const toks = String(cred || '').split(',').map((s) => s.trim()).filter(Boolean);
  if (!toks.length) return;
  const nm = (String(name || 'tg').replace(/[^A-Za-z0-9_-]+/g, '_') || 'tg');
  const g = byChat.get(c) || { name: nm, toks: [] };
  for (const t of toks) {
    if (seen.has(t)) continue;
    seen.add(t);
    g.toks.push(t);
  }
  byChat.set(c, g);
}

function on(v) {
  return v === true || v === 'true' || v === 1 || v === '1';
}

try {
  const { token, project } = await fsToken(sa);
  const db = fsClient(token, project);

  // 1) the older upload tab
  try {
    const doc = await db.getDoc('secrets/exttargets');
    for (const r of extRows(doc, key) || []) {
      if (String(r.provider || '').toLowerCase() !== 'telegram') continue;
      if (!on(r.on)) continue;
      add(r.name, r.cred, r.base);
    }
  } catch (e) { /* legacy store missing or unreadable: the pool below still works */ }

  // 2) نظام برو → تيليجرام (pool rows): every enabled, verified bot, as many as the admin added
  try {
    const doc = await db.getDoc('secrets/poolrows');
    const sealed = doc?.fields?._c?.stringValue;
    if (sealed) {
      const m = sealDec(key, 'secrets/poolrows', sealed) || {};
      const rows = new Map();
      for (const [k, v] of Object.entries(m)) {
        const i = String(k).lastIndexOf('_');
        if (i < 0) continue;
        const id = String(k).slice(0, i), f = String(k).slice(i + 1);
        if (!['KIND', 'TOKEN', 'CHAT', 'ON', 'NAME', 'REPO', 'ST'].includes(f)) continue;
        const r = rows.get(id) || {};
        r[f] = v;
        rows.set(id, r);
      }
      for (const r of rows.values()) {
        if (String(r.KIND || '').toLowerCase() !== 'tg') continue;
        if (!on(r.ON)) continue;
        add(r.NAME, r.TOKEN, r.CHAT);
      }
    }
  } catch (e) { /* pool unreadable: the secrets and the legacy store still publish */ }

  const out = [];
  for (const [chat, g] of byChat) out.push(`telegram|${g.name}|${g.toks.join(',')}|${chat}`);
  process.stdout.write(out.join('\n') + (out.length ? '\n' : ''));
} catch (e) {
  process.exit(0); // never break a publish because the app list could not be read
}
