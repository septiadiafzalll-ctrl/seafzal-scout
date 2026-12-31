#!/usr/bin/env python3
"""Seafzal Scout — a personal agent that lives on a Fly.io Sprite.

What it does
------------
Scout watches for free bug-bounty / security-research opportunities that fit
its owner: free to enter, no deposit, High/Critical scope preferred, and it
ranks them into a short daily briefing.

How it uses a Sprites connector (the Hack-mas requirement)
-----------------------------------------------------------
Scout never holds a credential. Inside a Sprite it discovers the GitHub
connector with:

    sprite-env connectors find github

If the match is "connected", it calls `connector.gateway_base_url + path`
with NO Authorization header — the Sprites gateway identifies the calling
Sprite, checks the access policy, and attaches the stored GitHub credential
server-side. The token never enters the Sprite, so this code (or a prompt
that tricks it) cannot leak it.

Outside a Sprite (local demo), there is no sprite-env and no gateway, so
Scout runs in demo mode with clearly-labelled sample data. You can also
point it at a gateway explicitly (URL only, still no key):

    GATEWAY_GITHUB_URL=https://api.sprites.dev/v1/gateway/github/<id> \
        python3 scout.py

Usage
-----
    python3 scout.py            # print today's briefing
    python3 scout.py --serve    # serve the briefing page on :8080
    python3 scout.py --json     # machine-readable briefing
"""

import argparse
import html
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

# ---------------------------------------------------------------------------
# Owner profile: what counts as a good opportunity for this hunter.
# ---------------------------------------------------------------------------
PROFILE = {
    "must_be_free": True,            # no entry fee, no deposit, no gas
    "kyc_ok_if_self_done": True,     # KYC is fine only when the owner does it
    "severity_floor": "High",        # Low findings are not chased
    "interests": ["bug bounty", "security", "vulnerability", "audit",
                  "smart contract", "web security", "responsible disclosure"],
    "avoid": ["deposit required", "entry fee", "stake required", "paid plan"],
}

SEARCH_QUERIES = [
    "bug bounty program security",
    "responsible disclosure vulnerability",
    "smart contract audit bounty",
]

# ---------------------------------------------------------------------------
# Connector discovery
# ---------------------------------------------------------------------------

def discover_github_gateway():
    """Return (gateway_base_url, status_note).

    Tries, in order: explicit env override, then sprite-env discovery
    (only present inside a Sprite). Returns (None, note) for demo mode.
    """
    env_url = os.environ.get("GATEWAY_GITHUB_URL", "").strip()
    if env_url:
        return env_url.rstrip("/"), "gateway URL from GATEWAY_GITHUB_URL"

    try:
        proc = subprocess.run(
            ["sprite-env", "connectors", "find", "github"],
            capture_output=True, text=True, timeout=20,
        )
        data = json.loads(proc.stdout)
    except Exception:
        return None, "no sprite-env here (not inside a Sprite) — demo mode"

    match = data.get("match")
    connector = data.get("connector") or {}
    if match == "connected" and connector.get("gateway_base_url"):
        return connector["gateway_base_url"].rstrip("/"), \
            "GitHub connector connected via Sprites gateway"
    if match in ("available", "restricted"):
        nxt = data.get("next_step") or connector.get("manage_url") or ""
        return None, f"GitHub connector is '{match}'. Next step: {nxt}"
    return None, "GitHub connector not set up yet — demo mode"


def gateway_get(base_url, path):
    """GET through the Sprites gateway. No Authorization header on purpose:
    the gateway identifies this Sprite and attaches the credential."""
    req = urllib.request.Request(
        base_url + path,
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": "seafzal-scout"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


# ---------------------------------------------------------------------------
# Opportunity collection + scoring
# ---------------------------------------------------------------------------

def fetch_opportunities(base_url):
    """Search GitHub (through the connector) for fresh bounty programs."""
    items, seen = [], set()
    for query in SEARCH_QUERIES:
        q = urllib.parse.quote(query + " in:name,description")
        path = f"/search/repositories?q={q}&sort=updated&order=desc&per_page=10"
        try:
            data = gateway_get(base_url, path)
        except Exception as exc:  # gateway denied / rate limited / offline
            items.append({"error": f"search '{query}' failed: {exc}"})
            continue
        for repo in data.get("items", []):
            if repo["full_name"] in seen:
                continue
            seen.add(repo["full_name"])
            items.append({
                "title": repo["full_name"],
                "url": repo["html_url"],
                "description": repo.get("description") or "",
                "stars": repo.get("stargazers_count", 0),
                "updated": repo.get("pushed_at", ""),
                "source": "GitHub via Sprites connector",
            })
    return items


DEMO_OPPORTUNITIES = [
    {"title": "example/free-bounty-list",
     "url": "https://github.com/example/free-bounty-list",
     "description": "Curated list of bug bounty programs with no entry fee, "
                    "High and Critical rewards, responsible disclosure.",
     "stars": 1200, "updated": "2026-12-30T00:00:00Z",
     "source": "DEMO sample data"},
    {"title": "example/smart-contract-audits",
     "url": "https://github.com/example/smart-contract-audits",
     "description": "Open smart contract audit contests, security research, "
                    "vulnerability rewards.",
     "stars": 640, "updated": "2026-12-29T00:00:00Z",
     "source": "DEMO sample data"},
    {"title": "example/paid-pentest-club",
     "url": "https://github.com/example/paid-pentest-club",
     "description": "Members only. Deposit required, entry fee applies.",
     "stars": 90, "updated": "2026-12-28T00:00:00Z",
     "source": "DEMO sample data"},
]


def score(item):
    """Rank an opportunity against the owner profile. Returns (score, why)."""
    text = (item["title"] + " " + item["description"]).lower()
    points, reasons = 0, []
    for word in PROFILE["interests"]:
        if word in text:
            points += 2
            reasons.append(f"matches '{word}'")
    for bad in PROFILE["avoid"]:
        if bad in text and f"no {bad}" not in text:
            points -= 10
            reasons.append(f"BLOCKED: '{bad}' (not free)")
    if "no entry fee" in text or "free" in text:
        points += 3
        reasons.append("free to enter")
    if "high" in text or "critical" in text:
        points += 3
        reasons.append("High/Critical scope")
    if item.get("stars", 0) >= 500:
        points += 1
        reasons.append("well-known project")
    return points, reasons


def build_briefing():
    base_url, note = discover_github_gateway()
    if base_url:
        raw = fetch_opportunities(base_url)
        mode = "live (GitHub connector)"
    else:
        raw = DEMO_OPPORTUNITIES
        mode = "demo (sample data)"
    ranked = []
    for item in raw:
        if "error" in item:
            ranked.append({**item, "score": -99, "reasons": []})
            continue
        points, reasons = score(item)
        ranked.append({**item, "score": points, "reasons": reasons})
    ranked.sort(key=lambda x: x["score"], reverse=True)
    return {
        "agent": "Seafzal Scout",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "connector_note": note,
        "profile": PROFILE,
        "opportunities": ranked,
    }


# ---------------------------------------------------------------------------
# Presentation
# ---------------------------------------------------------------------------

def print_briefing(brief):
    print(f"🔭 {brief['agent']} — daily briefing")
    print(f"   mode: {brief['mode']} | {brief['connector_note']}")
    print(f"   generated: {brief['generated_at']}\n")
    for item in brief["opportunities"]:
        if "error" in item:
            print(f"   ⚠️  {item['error']}")
            continue
        flag = "✅" if item["score"] > 0 else "⛔"
        print(f"{flag} [{item['score']:>3}] {item['title']}")
        print(f"      {item['description'][:110]}")
        print(f"      {item['url']}  ({item['source']})")
        if item["reasons"]:
            print(f"      why: {', '.join(item['reasons'])}")
        print()


def render_html(brief):
    rows = ""
    for item in brief["opportunities"]:
        if "error" in item:
            rows += f"<li>⚠️ {html.escape(item['error'])}</li>"
            continue
        flag = "✅" if item["score"] > 0 else "⛔"
        rows += (
            f"<li>{flag} <b>[{item['score']}]</b> "
            f"<a href='{html.escape(item['url'])}'>"
            f"{html.escape(item['title'])}</a><br>"
            f"<small>{html.escape(item['description'][:160])}<br>"
            f"why: {html.escape(', '.join(item['reasons']))} · "
            f"{html.escape(item['source'])}</small></li>"
        )
    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>Seafzal Scout</title>
<style>body{{font-family:system-ui;max-width:720px;margin:2rem auto;
padding:0 1rem;line-height:1.5}}li{{margin:.8rem 0}}</style></head>
<body><h1>🔭 Seafzal Scout</h1>
<p>A personal agent living on a Fly.io Sprite. It watches for free
bug-bounty opportunities through the GitHub Sprites connector — the
credential never enters the Sprite.</p>
<p><small>mode: {html.escape(brief['mode'])} ·
{html.escape(brief['connector_note'])}<br>
generated: {html.escape(brief['generated_at'])}</small></p>
<ul>{rows}</ul></body></html>"""


def serve(port=8080):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = render_html(build_briefing()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    print(f"Seafzal Scout serving on http://0.0.0.0:{port}")
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()


def main():
    parser = argparse.ArgumentParser(description="Seafzal Scout agent")
    parser.add_argument("--serve", action="store_true",
                        help="serve the briefing page on :8080")
    parser.add_argument("--json", action="store_true",
                        help="print the briefing as JSON")
    args = parser.parse_args()
    if args.serve:
        serve(port=int(os.environ.get("PORT", "8080")))
    elif args.json:
        print(json.dumps(build_briefing(), indent=2))
    else:
        print_briefing(build_briefing())


if __name__ == "__main__":
    main()
