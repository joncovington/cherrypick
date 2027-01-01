# cherrypick console

The cherrypick suite's one web surface: every module's read models plus the research and
interactive tooling, in one app on `http://127.0.0.1:5070/`.

> **⚠️ The console is not hardened. Keep it on this computer.** It has no login and was not built
> to face a network: anyone who can reach it sees your positions and results and can use its
> Config page, including the live-trading halt switch. It listens only on `127.0.0.1` (this
> computer) by design. **Never expose it to your local network or the internet**: no port
> forwarding, reverse proxy, tunnel (ngrok and the like) or remote-access sharing of the page.
> The settings editor (`run.py settings`, port 8804) is under the same rule.

## Prerequisites

- Node.js 22+ and pnpm 11 (`npm install -g pnpm@11`; the root installer does this for you)
- Python with the suite installed: the `run.py` launcher, the keyring read and the Config page's
  edits all go through it

## Build and run

```
cd packages/console
pnpm install
pnpm build
python run.py dashboard --serve
```

Normally you do not run this by hand — the supervisor keeps it up as an always-on resident job, and
`/console` opens it (and diagnoses it when it is down). Its log is `~/.cherrypick/logs/console/console.log`.

## Broker credential

One credential set serves the whole suite — the shared keyring entries every module reads
(`cherrypick-broker` service, `production:client_secret` / `production:refresh_token`) — and there
is exactly **one path for setting them**, the suite onboarding CLI:

```
python -m cherrypick.core.auth setup      # THE single setting path (hidden input)
```

If the store can't be read at startup (a slow or busy machine), the console keeps trying and its quotes start when it
succeeds. If there is no login at all, set one and restart the console.

The console places no order. At boot it probes the credential's scope live (scope rides on the refresh
token): a read-only token gets a warning, there and in the top bar. The console has no order path, so
nothing else changes until a trade-scoped token is rotated in. Inspection commands:

```
python run.py credentials show     # source + masked values
python run.py credentials probe    # validate now and report detected scope
```

## Development

```
pnpm dev:server   # Fastify on 127.0.0.1:5070, restarts on change
pnpm dev:web      # Vite on 127.0.0.1:5173, proxies /api and /ws to 5070
```

## Layout

- `shared/` — TypeScript types shared by server and web
- `server/` — Fastify backend on `127.0.0.1` only: module-store readers (read-only), the `/api`
  routes, and the console's own DXLink market-data session fanned out over WebSocket (`/ws`)
- `web/` — React + Vite single-page app
- `desktop/` — the optional Electron window (below)
- `run.py` — the Python launcher the supervisor runs

See `CLAUDE.md` for the data rules (read-only over module stores, reads the shared credential and
never writes it, no order path) and `docs/verify-notes.md` for the notes on the SDK, the keyring and read-only SQLite.

## Desktop window

`pnpm --filter @console/desktop start` opens the console in its own window (tray icon, remembered
size); `console-desktop.cmd` / `./console-desktop.sh` at the repo root do the same. It is a window
and nothing else — the supervisor still owns the server — and when the console is not answering it
says what went wrong rather than showing a connection error. See [desktop/README.md](desktop/README.md).

## Commands

```bash
pnpm install
pnpm build                        # build shared + server + the SPA + the desktop main process
pnpm dev:server                   # backend on :5070 with reload
pnpm dev:web                      # Vite on :5173, proxying /api and /ws to :5070
pnpm test                         # vitest
node tools/guard-mutants.mjs      # each guard fails under its mutant (tools/guard-mutants/mutants.mjs)
pnpm typecheck                    # tsc --noEmit across all three workspaces
python run.py dashboard --serve   # what the supervisor's `console` job invokes
pnpm --filter @console/desktop start   # the desktop window
pnpm ui-check --route /meic/performance --expect "clearly making money"   # drive the REAL browser
```
