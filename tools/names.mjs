// names: print the decoded name fields of given live titles (for rebuilding from source). Reads only /cat/index.json.
import { sealDec } from './fs.mjs';
const idx = await (await fetch('https://filmko-main.web.app/cat/index.json?x=' + Date.now())).json();
const want = new Set(process.argv.slice(2));
for (const t of idx.titles) if (want.has(t.id)) { let m = {}; try { m = sealDec(process.env.SEAL_KEY, t.id, t.d._c); } catch {} console.log('NM\t' + [t.id, m.name || '', m.nameEn || '', m.originalName || '', m.year || m.releaseYear || '', m.section || m.type || ''].join('\t')); }
