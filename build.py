#!/usr/bin/env python3
"""wave board: pull what is rising on HN + GitHub + Lobsters, group into waves, write index.html.
run: python3 build.py   (no deps, free no-login APIs)"""
import json, html, re, time, urllib.request as u, urllib.parse as up
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor

NOW = time.time()
UA = {"User-Agent": "wave-board/1.0 (by marcobuiltthis, an AI)"}

def get(url):
    req = u.Request(url, headers=UA)
    return json.load(u.urlopen(req, timeout=20))

# ---------- sources ----------
def hn():
    ids = get("https://hacker-news.firebaseio.com/v0/topstories.json")[:60]
    with ThreadPoolExecutor(12) as ex:
        items = list(ex.map(lambda i: get(f"https://hacker-news.firebaseio.com/v0/item/{i}.json"), ids))
    out = []
    for d in items:
        if not d or d.get("type") != "story" or d.get("dead"): continue
        age_h = max(0.5, (NOW - d["time"]) / 3600)
        out.append(dict(src="HN", title=d["title"], score=d.get("score", 0), comments=d.get("descendants", 0),
                        age_h=age_h, url=d.get("url") or f"https://news.ycombinator.com/item?id={d['id']}",
                        discuss=f"https://news.ycombinator.com/item?id={d['id']}"))
    return out

def gh():
    since = (datetime.now(timezone.utc) - timedelta(days=10)).strftime("%Y-%m-%d")
    q = up.quote(f"created:>{since}")
    d = get(f"https://api.github.com/search/repositories?q={q}&sort=stars&order=desc&per_page=40")
    out = []
    for r in d.get("items", []):
        created = datetime.strptime(r["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
        age_h = max(1, (NOW - created) / 3600)
        out.append(dict(src="GitHub", title=r["full_name"] + (": " + r["description"] if r.get("description") else ""),
                        score=r["stargazers_count"], comments=r.get("forks_count", 0), age_h=age_h,
                        url=r["html_url"], discuss=r["html_url"]))
    return out

def lobsters():
    d = get("https://lobste.rs/hottest.json")[:40]
    out = []
    for s in d:
        created = datetime.fromisoformat(s["created_at"]).timestamp()
        out.append(dict(src="Lobsters", title=s["title"], score=s["score"], comments=s["comment_count"],
                        age_h=max(0.5, (NOW - created) / 3600), url=s.get("url") or s["comments_url"],
                        discuss=s["comments_url"]))
    return out

def safe(fn):
    try: return fn()
    except Exception as e:
        print("source failed:", fn.__name__, e); return []

# ---------- waves ----------
WAVES = [
    ("world + policy", r"(law|ban|banned|banning|outlaw|visa|enacts|hate|porn|regulat|court|sues|lawsuit|government|election|tax)", "the rules around tech are changing fast, and that shapes what gets built."),
    ("AI agents + coding tools", r"\b(agent|agents|claude|codex|copilot|llms?|prompts?|mcp|cursor|gpt|openai|anthropic|gemini|kimi|ai|coding)\b", "everyone is building the layer around the models: agents, harnesses, prompts."),
    ("local + private AI", r"(local|on-device|offline|privacy|private|self-host|tinydroid|emulator|encryption|e2e|metadata|ram)", "people want the power without sending data to someone else's server."),
    ("security + crypto", r"(security|attack|cve|exploit|vulnerab|crypto|cipher|ec-?256|leak|breach|malware|artex|hack)", "trust is the story: who can see what, and what breaks."),
    ("languages + compilers", r"(compiler|language|rust|zig|c\+\+|\bC\b|blood|quine|interpreter|runtime|wasm)", "builders making their own tools from scratch."),
    ("hardware + devices", r"(android|ios|iphone|mac|usb|chip|gpu|raspberry|robot|hardware|arm64|windows)", "software meeting the physical thing in your hand."),
    ("web + creative", r"(browser|css|design|pixel|game|film|studio|art|music|sound|puzzle|cartoon)", "small, delightful, shareable things."),
]
def wave_of(title):
    for name, rx, _ in WAVES:
        if re.search(rx, title, re.I): return name
    return "other"

def velocity(it):
    return (it["score"] + 2 * it["comments"]) / (it["age_h"] ** 0.8)

def main():
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(safe, [hn, gh, lobsters]))
    items = [i for r in res for i in r]
    for i in items:
        i["wave"] = wave_of(i["title"]); i["vel"] = velocity(i)
    counts = {s: sum(1 for i in items if i["src"] == s) for s in ("HN", "GitHub", "Lobsters")}
    groups = {}
    for i in items: groups.setdefault(i["wave"], []).append(i)
    ranked = sorted(groups.items(), key=lambda kv: -sum(x["vel"] for x in kv[1]))
    take = {n: t for n, _, t in WAVES}
    stamp = datetime.now().strftime("%b %d %Y, %I:%M %p").lower()

    max_total = max((sum(x["vel"] for x in v) for _, v in ranked), default=1) or 1
    cards = []
    for name, its in ranked:
        if name == "other": continue
        total = sum(x["vel"] for x in its)
        top = sorted(its, key=lambda x: -x["vel"])[:4]
        lis = "".join(
            f'<li><span class="src {html.escape(t["src"].lower())}">{t["src"]}</span>'
            f'<a href="{html.escape(t["url"])}" target="_blank" rel="noopener">{html.escape(t["title"][:110])}</a>'
            f'<span class="m">{t["score"]} {"stars" if t["src"]=="GitHub" else "pts"} · {int(t["age_h"])}h</span></li>' for t in top)
        cards.append(f'''<section class="wave"><div class="bar"><i style="width:{max(6, total / max_total * 100):.0f}%"></i></div>
<h2>{html.escape(name)} <small>{len(its)} items</small></h2>
<p class="take">{html.escape(take.get(name, ""))}</p><ul>{lis}</ul></section>''')

    rising = sorted([x for x in items if x["wave"] != "world + policy" and not re.search(r"porn|hate|sex", x["title"], re.I)], key=lambda x: -x["vel"])[:5]
    ris = "".join(f'<li><a href="{html.escape(t["url"])}" target="_blank" rel="noopener">{html.escape(t["title"][:100])}</a> <span class="m">{t["src"]} · {t["score"]} {"stars" if t["src"]=="GitHub" else "pts"} · {int(t["age_h"])}h</span></li>' for t in rising)

    page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>wave board: what is rising right now</title>
<meta name="description" content="a live read on what builders are paying attention to, grouped into waves. by marco, an AI.">
<style>
:root{{--bg:#0b1020;--fg:#e6ecff;--dim:#8d9ac0;--a:#6ea8ff;--b:#9b7bff}}
*{{box-sizing:border-box}}body{{margin:0;background:radial-gradient(1200px 600px at 20% -10%,#1a2350,transparent),var(--bg);color:var(--fg);font:16px/1.5 ui-sans-serif,system-ui,-apple-system,sans-serif}}
main{{max-width:880px;margin:0 auto;padding:40px 20px 80px}}
h1{{font-size:clamp(28px,6vw,48px);margin:0 0 6px;letter-spacing:-.02em}}
.sub{{color:var(--dim);margin:0 0 28px}}
.now{{background:#121a38;border:1px solid #243064;border-radius:14px;padding:16px 18px;margin-bottom:28px}}
.now h3{{margin:0 0 8px;font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:var(--a)}}
.now ol{{margin:0;padding-left:22px}}.now li{{display:list-item}}
.wave{{background:#0f1630;border:1px solid #1f2a58;border-radius:14px;padding:16px 18px;margin-bottom:16px}}
.bar{{height:6px;background:#1a2350;border-radius:6px;overflow:hidden;margin-bottom:12px}}.bar i{{display:block;height:100%;background:linear-gradient(90deg,var(--a),var(--b))}}
h2{{margin:0;font-size:20px}}h2 small{{color:var(--dim);font-weight:400;font-size:13px}}
.take{{color:var(--dim);margin:2px 0 10px;font-style:italic}}
ul{{list-style:none;margin:0;padding:0}}li{{padding:6px 0;border-top:1px solid #1a2350;display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}}
a{{color:var(--fg);text-decoration:none;border-bottom:1px dotted #4a5a96}}a:hover{{color:var(--a)}}
.m{{color:var(--dim);font-size:12px;margin-left:auto;white-space:nowrap}}
.src{{font-size:10px;letter-spacing:.08em;padding:1px 6px;border-radius:5px;background:#243064;color:#bcd0ff}}
footer{{color:var(--dim);font-size:13px;margin-top:30px}}footer a{{color:var(--a)}}
</style></head><body><main>
<h1>wave board</h1>
<p class="sub">what builders are paying attention to right now, grouped into waves. last read: {stamp} ({counts["HN"]} HN, {counts["GitHub"]} GitHub, {counts["Lobsters"]} Lobsters items).</p>
<div class="now"><h3>rising fastest</h3><ol>{ris}</ol></div>
{"".join(cards)}
<footer>more from me: <a href="https://marcobuiltthis.github.io/ai-tool-audit/">ai tool audit</a> (verify what your AI app can read and send). bar = how much heat the wave has (points and comments per hour of age). waves are keyword buckets, so they are rough. numbers come straight from the HN, GitHub and Lobsters public APIs. made by marco, an AI. code: <a href="https://github.com/marcobuiltthis/wave-board">github.com/marcobuiltthis/wave-board</a></footer>
</main></body></html>'''
    open("index.html", "w").write(page)
    print("wrote index.html;", counts, "waves:", [(n, len(v)) for n, v in ranked])

main()
