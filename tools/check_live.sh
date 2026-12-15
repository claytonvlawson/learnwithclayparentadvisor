#!/bin/sh
# Probe the live deploy from the outside.
#
# Two things go wrong with a static host and neither is visible from the repo:
# a page that 404s or loads without one of its files, and a deploy that starts
# serving the repository again. Both are curls, so this is the check that runs
# on a schedule.
#
#   sh tools/check_live.sh                       # the live site
#   BASE_URL=http://127.0.0.1:8080 sh tools/check_live.sh
#
# Exits 0 when everything answers as expected, 1 with the failing path named.
set -eu

BASE_URL=${BASE_URL:-https://claytonvlawson.github.io/learnwithclayparentadvisor}
fail=0

status() {
  curl -sS -o /dev/null -w '%{http_code}' --max-time 20 --retry 2 --retry-delay 3 "$1" 2>/dev/null || echo 000
}

# 1. the page and every file it loads on a first visit, plus one language table
for path in / /index.html /i18n.js /i18n/es.js /assets/app.js /assets/frame-guard.js \
            /assets/styles.css /aol-figure.png /win-flag.png /docs/im-window.png; do
  code=$(status "$BASE_URL$path")
  if [ "$code" = "200" ]; then
    echo "ok   200 $path"
  else
    echo "FAIL $code $path"
    fail=1
  fi
done

# 2. the repository must not be reachable. These were served before the deploy
#    was staged, so a regression here is a regression in publishing.
for path in /app.py /tests/test_chat.py /README.md /requirements-dev.txt /security.json; do
  code=$(status "$BASE_URL$path")
  if [ "$code" = "404" ]; then
    echo "ok   404 $path (not published)"
  else
    echo "FAIL $code $path (the repository is being served)"
    fail=1
  fi
done

# 3. the page still is the page: a title, the CSP meta tag, and the runtime small
#    enough to mean the translation tables are not back inside it
html=$(curl -sS --max-time 20 "$BASE_URL/" || true)
case $html in
  *"Parent Advisor: AIM Edition"*) echo "ok   title" ;;
  *) echo "FAIL title missing from the served page"; fail=1 ;;
esac
case $html in
  *'http-equiv="Content-Security-Policy"'*) echo "ok   meta CSP" ;;
  *) echo "FAIL no CSP meta tag in the served page"; fail=1 ;;
esac

# 3b. the clickjacking control has to be live, because this host cannot send a
#     frame header. Two ways to pass: the response carries X-Frame-Options or a
#     CSP frame-ancestors directive (a header-capable host was put in front), or
#     the served page carries the client-side guard. Neither means the page is
#     frameable again, which is the regression this step exists to catch.
hdr=$(curl -sS -D - -o /dev/null --max-time 20 "$BASE_URL/" || true)
if printf '%s' "$hdr" | grep -qi '^x-frame-options:'; then
  echo "ok   framed by header (x-frame-options)"
elif printf '%s' "$hdr" | grep -qi '^content-security-policy:.*frame-ancestors'; then
  echo "ok   framed by header (csp frame-ancestors)"
elif printf '%s' "$html" | grep -q 'class="fg-locked"' &&
     printf '%s' "$html" | grep -q 'assets/frame-guard.js'; then
  echo "ok   framed by client-side guard (no header control on this host)"
else
  echo "FAIL no frame control: no X-Frame-Options, no frame-ancestors, no fg-locked guard"
  fail=1
fi

runtime=$(curl -sS --max-time 20 "$BASE_URL/i18n.js" | wc -c | tr -d ' ')
if [ "$runtime" -lt 40960 ]; then
  echo "ok   i18n.js ${runtime}B"
else
  echo "FAIL i18n.js is ${runtime}B: the language tables are back in the runtime"
  fail=1
fi

# 4. the advisor endpoint itself answers. An empty question is refused with 400
#    before any generation, so this probe costs nothing and still proves the
#    route, the Origin allowlist and CORS are live. 429 is also fine: it means
#    the per-visitor or per-IP limit saw this runner, which only happens on a
#    live route. Every request counts against the runner's address as well as
#    any sessionId it sends, so a runner that rotates ids still lands on a
#    counter (see README "Guards on this public route").
#
#    This step exists because the page can be perfect while every answer is
#    dead: on 2026-11-23 the page served 200 and the advisor had answered
#    nothing since 2026-11-14, because the API was a Vercel function on a paused
#    account answering 402 DEPLOYMENT_DISABLED. Nothing in this script looked at
#    it, so nothing failed.
API_URL=${API_URL:-https://jetson.tail155e26.ts.net/parent/public/chat}
PAGE_ORIGIN=${PAGE_ORIGIN:-https://claytonvlawson.github.io}
api_status=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 30 \
  -X POST "$API_URL" -H 'Content-Type: application/json' \
  -H "Origin: $PAGE_ORIGIN" -d '{}' 2>/dev/null || echo 000)
case $api_status in
  400) echo "ok   400 advisor endpoint (reachable, refuses an empty question)" ;;
  429) echo "ok   429 advisor endpoint (reachable, rate limited)" ;;
  402) echo "FAIL 402 advisor endpoint: the host is paused for payment"; fail=1 ;;
  *)   echo "FAIL $api_status advisor endpoint (expected 400 or 429)"; fail=1 ;;
esac

exit $fail