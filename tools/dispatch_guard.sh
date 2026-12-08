#!/usr/bin/env bash
# حارس واحد قبل أي dispatch لـakwam — واعي بالوضع.
# بيمنع بس لو فيه تشغيلة *بنفس الوضع* لسه مفتوحة (auto مع auto، name مع name...).
# الأوضاع المختلفة ليها مجموعات تزامن مختلفة أصلاً، فطلب المستخدم بالاسم ما يستناش ورا مسح تلقائي طويل.
# الاستخدام:  bash tools/dispatch_guard.sh [auto|old|name|card]
set -u
M="${1:-auto}"
R="${GITHUB_REPOSITORY:-aaaaaaaaaaaaaana-tech/filmko-jobs}"
open_titles="$(gh run list -R "$R" -w akwam.yml -L 20 --json status,displayTitle -q '.[]|select(.status!="completed")|.displayTitle' 2>/dev/null || echo '')"
n="$(printf '%s\n' "$open_titles" | grep -cx "akwam $M" || true)"
case "${n:-0}" in ''|*[!0-9]*) n=0 ;; esac
if [ "$n" -gt 0 ]; then
  echo "dispatch guard: $n akwam $M run(s) still open — not dispatching another $M"
  exit 1
fi
echo "dispatch guard: clear for $M"
exit 0
