# tools/park_link.sh - سجل اللينك الميت: محاولة أولى = retry واحد، محاولة تانية = park في tools/parked.tsv
# الطابور (redo_drain) بيتخطى أي id موجود في tools/parked.tsv، فالميت ما بيقفلش الطابور ولا بيلف.
# Usage: park_link <id> [reason]   -> 0 = attempt recorded (retry once) | 10 = parked
park_link() {
  local id="${1:-}" reason="${2:-link_dead}" f="tools/park_attempts.tsv" p="tools/parked.tsv" now n
  [ -n "$id" ] || return 0
  now="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  touch "$f"
  n="$(awk -F'\t' -v i="$id" '$1==i{print $2}' "$f" | tail -1)"
  case "$n" in ''|*[!0-9]*) n=0 ;; esac
  n=$((n + 1))
  awk -F'\t' -v i="$id" '$1!=i' "$f" > "$f.tmp" 2>/dev/null || true
  printf '%s\t%s\t%s\t%s\n' "$id" "$n" "$now" "$reason" >> "$f.tmp"
  mv "$f.tmp" "$f"
  if [ "$n" -ge 2 ]; then
    touch "$p"
    cut -f1 "$p" 2>/dev/null | grep -qxF "$id" || printf '%s\t%s\t%s\n' "$id" "$now" "$reason" >> "$p"
    echo "PARKED $id after $n failed attempt(s): $reason"
    return 10
  fi
  echo "PARK_ATTEMPT $id $n/2: $reason (one retry allowed)"
  return 0
}

# park_hard <id> <reason>: park من أول مرة (من غير retry) - لأعطال مش هتتحل بإعادة المحاولة
# زي المصدر اللي بيقدم ملف مقطوع: نفس اللينك هيرجع نفس الملف القصير كل مرة.
park_hard() {
  local id="${1:-}" reason="${2:-terminal}" f="tools/park_attempts.tsv" p="tools/parked.tsv" now
  [ -n "$id" ] || return 0
  now="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  touch "$f" "$p"
  awk -F'\t' -v i="$id" '$1!=i' "$f" > "$f.tmp" 2>/dev/null || true
  printf '%s\t%s\t%s\t%s\n' "$id" "99" "$now" "$reason" >> "$f.tmp"
  mv "$f.tmp" "$f"
  cut -f1 "$p" 2>/dev/null | grep -qxF "$id" || printf '%s\t%s\t%s\n' "$id" "$now" "$reason" >> "$p"
  echo "PARKED_HARD $id: $reason (terminal - needs a different source, no retry)"
  return 10
}

# dead_end <en-message> <ar-message>: park on the second failure, never fail the run when parked
dead_end() {
  local en="${1:-dead link}" ar="${2:-اللينك ميت}" rc=0
  park_link "$VID" link_dead || rc=$?
  pjstatus fetch failed link_dead "$ar"
  if [ "$rc" = 10 ]; then echo "parked: $en - not retried again"; exit 0; fi
  echo "$en - attempt recorded, will retry once"; exit 1
}
