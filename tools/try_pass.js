// tools/try_pass.js - which of the repo secrets opens an existing encrypted backup archive?
// Prints secret NAMES only, never a value. A wrong passphrase fails the GCM tag, so a hit is proof.
const crypto = require("crypto"), fs = require("fs");
const raw = Buffer.from(fs.readFileSync(process.argv[2], "utf8").trim(), "base64");
const salt = raw.subarray(0, 16), iv = raw.subarray(16, 28), ct = raw.subarray(28);
const cands = [
  ["BACKUP_PASSPHRASE", process.env.C_BACKUP], ["PACK_PASS", process.env.C_PACK], ["KS_PASS", process.env.C_KS],
  ["SEAL_KEY", process.env.C_SEAL], ["ENC_KEY_B64", process.env.C_ENC], ["CF_API_TOKEN", process.env.C_CF],
  ["HF_TOKEN", process.env.C_HF], ["TMDB_KEY", process.env.C_TMDB], ["CAT_PASS", process.env.C_CAT],
];
let hit = false;
for (const [n, v] of cands) {
  if (!v) { console.log(n + ": not set in this repo"); continue; }
  try {
    const key = crypto.pbkdf2Sync(Buffer.from(v, "utf8"), salt, 200000, 32, "sha256");
    const d = crypto.createDecipheriv("aes-256-gcm", key, iv);
    d.setAuthTag(ct.subarray(ct.length - 16));
    const out = Buffer.concat([d.update(ct.subarray(0, ct.length - 16)), d.final()]);
    console.log(n + ": OPENS THE ARCHIVE (" + out.length + " bytes)");
    hit = true;
  } catch (e) { console.log(n + ": no"); }
}
if (!hit) console.log("none of the secrets in this repo opens the archive");
