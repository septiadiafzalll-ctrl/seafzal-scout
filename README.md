# 🔭 Seafzal Scout

A personal agent that lives on a **Fly.io Sprite** and watches for free
bug-bounty / security-research opportunities that actually fit its owner:
free to enter, no deposit, High/Critical scope preferred. It ranks what it
finds into a short daily briefing, so the human only reads the good stuff.

Built during **Fly.io Hack-mas 2026** (Dec 26, 2026 – Jan 1, 2027).

## The connector (Hack-mas requirement)

Scout uses the **GitHub Sprites connector** and never holds a credential:

1. Inside the Sprite it discovers the connector:
   `sprite-env connectors find github`
2. If the match is `connected`, it calls
   `connector.gateway_base_url + /search/repositories?...`
   with **no `Authorization` header**. The Sprites gateway identifies the
   calling Sprite, checks the access policy, and attaches the stored
   GitHub credential server-side.
3. The GitHub token never enters the Sprite, so neither this code nor a
   prompt-injected agent can read or leak it.

If the connector is `available` or `restricted`, Scout prints the exact
`next_step` from discovery instead of failing silently. Outside a Sprite
(local demo) it runs on clearly-labelled sample data — no fake "live"
results, ever.

## Run it

```bash
python3 scout.py            # print today's briefing
python3 scout.py --json     # machine-readable briefing
python3 scout.py --serve    # briefing page on http://localhost:8080
```

Python 3 standard library only. No dependencies, no secrets in this repo.

To point it at a gateway explicitly (URL only, still no key):

```bash
GATEWAY_GITHUB_URL=https://api.sprites.dev/v1/gateway/github/<connection_id> \
    python3 scout.py
```

## Run it on a Sprite

```bash
curl -L https://fly.io/install.sh | sh
fly auth login
fly sprites create -o <your-org> seafzal-scout
```

Then, in the Fly.io dashboard: **your organization → Connectors →
Add connection → GitHub** (OAuth), and grant the connection access to the
`seafzal-scout` Sprite (access is deny-by-default). Copy `scout.py` into
the Sprite and run `python3 scout.py --serve`; the Sprite pauses when
idle and wakes on the next request, files intact.

## How ranking works

Each opportunity is scored against the owner profile in `scout.py`:
interest keywords (bug bounty, audit, responsible disclosure…), a bonus
for "free to enter" and High/Critical scope, and a hard penalty for
anything that smells like a deposit, entry fee, or required stake.
The briefing shows the score and the reasons, so every ranking is
explainable.
