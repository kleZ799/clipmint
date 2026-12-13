# The anonymous launch count

ClipMint can send one anonymous count each time it starts, if the person says
yes. This folder is the receiving end: a small Cloudflare Worker that keeps one
record per install per day.

Until the Worker is deployed and its address is put in `shorts_generator/config.py`
(`PING_URL`), the app sends nothing and never asks.

## What is stored

Per request: a random 32-character ID made on the person's PC, the app version,
the operating system name, and the day. The Worker's code does not read, store
or log the request's IP address. The hosting company, Cloudflare, sees every
connection as part of running the service; that is outside this code. Records
expire after about 13 months.

## Deploy it (once)

You need a free Cloudflare account and Node.js.

```powershell
npm install -g wrangler
wrangler login
cd analytics
wrangler kv namespace create PINGS
```

The last command prints an `id`. Create `analytics/wrangler.toml` with it:

```toml
name = "clipmint-launch-count"
main = "ping-worker.js"
compatibility_date = "2026-12-01"

[[kv_namespaces]]
binding = "PINGS"
id = "PASTE_THE_ID_HERE"
```

Then deploy:

```powershell
wrangler deploy
```

It prints an address like `https://clipmint-launch-count.YOUR-NAME.workers.dev`.
Put that in `shorts_generator/config.py` as the default for `PING_URL`, then
build a release.

## Reading the count

Installs that started on a given day (replace the date):

```powershell
wrangler kv key list --binding PINGS --prefix "day:2026-12-14:" | ConvertFrom-Json | Measure-Object | Select-Object -ExpandProperty Count
```

Each record is one install, counted once per day, however many times it opened.

## Limits to know

- The free Cloudflare plan allows 1,000 KV writes a day. Past that, launches are
  not recorded, and the app does not notice. If the app gets busy, move to the
  paid plan or switch to Workers Analytics Engine.
- A record is one install per day, not one person. A person on two PCs counts twice.
