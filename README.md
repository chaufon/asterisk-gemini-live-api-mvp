# Asterisk – Gemini Live API Voice Bridge

*[Leer en español](README.es.md)*

An MVP that connects a dockerized Asterisk PBX to the [Gemini Live API](https://ai.google.dev/gemini-api/docs/live-api). Two SIP extensions can call each other directly; a third extension routes the call's audio into a real-time voice conversation with Gemini.

Start here for the *how*. For the *why* behind each decision, see `CONTEXT.md` (glossary) and `docs/adr/` (architecture decisions). For a deep, section-by-section reference to every config file and module — useful if you're about to hand-edit something — see `DOCS.md`.

## Architecture

```
                    ┌─────────────────────────┐
  Phone/Webphone ───┤   Asterisk (PJSIP)      │
   (1001 ⇄ 1002)    │   extensions.conf       │
                    │                         │
                    │   8888 ──AudioSocket──┐ │
                    └────────────────────────┼─┘
                                             │ TCP, 8kHz PCM16LE
                                             ▼
                              ┌───────────────────────────┐
                              │  Gemini Media Gateway      │
                              │  (Python asyncio service)  │
                              │  resample 8k⇄16k/24k       │
                              └─────────────┬──────────────┘
                                            │ WebSocket
                                            ▼
                                    Gemini Live API
```

Three containers, wired by `docker-compose.yml`:

- **`asterisk`** — plain Asterisk 22, built from source (see "Why Asterisk is built from source" below), `network_mode: host` for SIP/RTP. Config in `asterisk/conf/`.
- **`gemini-media-gateway`** — Python service in `gemini-media-gateway/`. Terminates the AudioSocket TCP connection from extension `8888`, resamples audio, and streams it to/from Gemini over a WebSocket session.
- **`webphone`** — nginx serving [Browser-Phone](https://github.com/InnovateAsterisk/Browser-Phone) as static files, for calling `1001`/`1002` from a browser.

Everything is scoped to **localhost on a single machine** — see "Deploying on another machine" below for exactly what that requires and doesn't require.

## Deploying on another machine

This MVP is agnostic to CPU architecture, core count, and RAM — Asterisk and the gateway are both light enough to run on modest hardware, and nothing here is tuned to a specific machine's specs.

It is **not** agnostic to host OS. The one hard requirement is:

- **A Linux Docker host** — bare metal, a Linux VM, or WSL2 with Docker Engine installed directly inside the distro (not just Docker Desktop's Windows integration).

This is a direct consequence of a deliberate design choice, not an oversight: the `asterisk` service runs with `network_mode: host` ([ADR-0004](docs/adr/0004-host-networking-for-asterisk-container.md)) rather than a bridge network with explicit port mappings, to sidestep the NAT/SDP address-mismatch problems that are Dockerized Asterisk's most common source of one-way/no-audio bugs. Host networking only works the way this project needs on a Linux kernel — Docker Desktop on macOS/Windows runs containers inside a Linux VM and does not expose host networking to the container the same way, so SIP/RTP would not reach it there.

Everything else needed to move to a different machine is ordinary:

1. Install Docker Engine + the Docker Compose plugin (any reasonably recent version).
2. Copy this repository over (git clone, tarball, whatever).
3. Follow "Quick start" below — same steps regardless of the machine.

No GPU, no specific kernel version beyond a modern Linux, no pinned CPU features. The only moving part that depends on the host is the Linux networking requirement above.

## Quick start

```bash
cp .env.example .env
# edit .env: set GEMINI_API_KEY to a real key from https://aistudio.google.com/apikey
docker compose up --build -d
docker compose ps   # all three services should show "Up"
```

First build takes a few minutes — the Asterisk image compiles from source (see [ADR-0001](docs/adr/0001-plain-asterisk-over-freepbx.md) and "Why Asterisk is built from source" below). Subsequent builds are cached.

## Calling in

Two ways to reach extensions `1001`/`1002`:

**Browser webphone** (primary path, working, [ADR-0005](docs/adr/0005-browser-webphone-over-desktop-softphones.md)):
1. Visit `https://localhost:8089` once and accept the self-signed certificate warning — the WebSocket connection silently fails otherwise.
2. Open `http://localhost:8080` (twice, for two extensions).
3. In each instance's settings: WebSocket Server `wss://localhost:8089/ws`, Domain `localhost`, Username `1001`/`1002`, Password `changeme1001`/`changeme1002`.

**Desktop softphone** (e.g. Linphone Desktop, plain UDP) — **registers, but call audio is currently broken.** Both endpoints mandate DTLS-SRTP media encryption (`webrtc=yes` with no `media_encryption_optimistic`), which a plain SIP/UDP client cannot negotiate. See [ADR-0005](docs/adr/0005-browser-webphone-over-desktop-softphones.md) and `DOCS.md` for the fix (adding `media_encryption_optimistic=yes`). Use the browser webphone for now.

Either way (once audio works): call `1001` → `1002` to confirm two-way audio, then call `8888` to talk to Gemini.

## Operating the stack

**Start / stop / restart:**

```bash
docker compose up -d              # start all three services (detached)
docker compose stop                # stop containers, keep them (fast restart later)
docker compose start               # start them again
docker compose down                # stop and remove containers
docker compose restart asterisk    # restart one service
```

`asterisk`'s config files are bind-mounted, but editors that save by
writing-then-renaming detach the container from the new file — `pjsip
reload`/`dialplan reload` won't see the change. After editing
`pjsip.conf`/`extensions.conf`/`http.conf`, always `docker compose restart
asterisk` (see `DOCS.md`'s bind-mount gotcha for why).

`gemini-media-gateway`'s code is copied into the image at build time, not
bind-mounted — a plain `restart` reruns the *old* image. After changing
anything under `gemini-media-gateway/`, rebuild it:

```bash
docker compose up --build -d gemini-media-gateway
```

**Logs:**

```bash
docker compose logs -f asterisk               # one service, follow
docker compose logs -f gemini-media-gateway
docker compose logs -f                        # all services
```

**Asterisk CLI:**

```bash
docker exec -it $(docker compose ps -q asterisk) asterisk -rvvv
```

Run this in your own terminal (an interactive TTY is required). For a single
command without attaching a console:

```bash
docker exec $(docker compose ps -q asterisk) asterisk -rx "<command>"
```

**Useful CLI commands once inside:**

```
pjsip show endpoints              # registration status for 1001/1002
pjsip show endpoint 1001          # one endpoint's full config, incl. media_encryption
dialplan show internal            # the loaded dialplan
core show channels                # active calls right now
module show like codec_opus       # confirm the Opus translator loaded
core show application AudioSocket # confirm AudioSocket is registered (see "Why Asterisk is built from source")
```

**Debug/trace toggles** (also CLI commands; verbose SIP/RTP tracing for
diagnosing call problems):

```
pjsip set logger on   # / off — full SIP message tracing
rtp set debug on      # / off — RTP packet tracing
core set verbose 3    # console verbosity (0 = quiet)
```

These are runtime-only — nothing is written to a config file, and every one
resets the next time the `asterisk` container restarts.

## Project layout

```
asterisk/
  Dockerfile              # builds Asterisk 22 from source with AudioSocket enabled
  conf/
    pjsip.conf             # extensions 1001/1002 (UDP + WSS/WebRTC), transport-wss
    extensions.conf        # dialplan: 1001↔1002 direct dial, *43 echo test, 8888→AudioSocket
    http.conf               # Asterisk's built-in HTTP server — actually terminates
                             # the WSS TLS connection (PJSIP's transport-wss just
                             # declares "use websocket"; see the comments in both files)
webphone/
  Dockerfile               # nginx + Browser-Phone static files
gemini-media-gateway/
  gateway/
    protocol.py            # AudioSocket wire protocol (frame encode/decode)
    resample.py            # 8kHz ⇄ 16kHz/24kHz PCM resampling (stateful, phase-continuous)
    gemini_session.py       # thin wrapper around the google-genai Live API SDK
    server.py               # the AudioSocket TCP server tying it all together
    main.py                 # entrypoint: env config, wiring, asyncio.run
  tests/                   # pytest + pytest-asyncio, one file per module above
docs/
  adr/                     # architecture decisions and why each was made
CONTEXT.md                 # domain glossary — canonical terms, what to avoid
DOCS.md                    # section-by-section reference for manual editing
docker-compose.yml
.env.example
```

## Why Asterisk is built from source

Debian's `asterisk` apt package (any recent release) doesn't build the AudioSocket module (`app_audiosocket`/`res_audiosocket`) — it's excluded from Debian's package build. This is **not visible** in `dialplan show internal`, since Asterisk parses dialplan text without resolving application names; it only fails at call time with `No application 'AudioSocket'`. The `asterisk/Dockerfile` instead compiles Asterisk 22 from `downloads.asterisk.org` with `menuselect --enable app_audiosocket --enable res_audiosocket --enable codec_opus`. Sangoma's own apt repo (`packages.asterisk.org`) is a possible alternative, but may be unreachable depending on network/firewall restrictions — worth trying if you hit network trouble building from source.

If you ever change the Asterisk image, verify AudioSocket didn't silently disappear again:
```bash
docker exec $(docker compose ps -q asterisk) asterisk -rx "core show application AudioSocket"
# must show a real synopsis, NOT "Your application(s) is (are) not registered"
```

## Testing

```bash
cd gemini-media-gateway
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -v
```

21 tests, all pure unit/integration tests against fakes — nothing here needs Docker or a real Gemini API key.

## Known limitations / good next steps

- **Desktop/UDP softphone audio is currently broken** (see "Calling in" above) — both endpoints mandate DTLS-SRTP with no optimistic fallback, so a plain SIP/UDP client registers but gets no usable audio. Fix: add `media_encryption_optimistic=yes` to both endpoints in `pjsip.conf` (see [ADR-0005](docs/adr/0005-browser-webphone-over-desktop-softphones.md)).
- **No barge-in.** Gemini's `interrupted` signal is ignored — if you talk over a reply, it plays out in full rather than stopping. Likely the first thing you'll notice.
- **`gemini-media-gateway/tests/test_server.py`'s fake session** still models the old "stays open forever" assumption rather than the SDK's real per-turn `receive()` behavior, so it gives zero coverage of the multi-turn continuation logic in `audio_frames()` (that regression *is* covered, just at the `test_gemini_session.py` unit level). Worth fixing if you touch `server.py` again.
- `server.py` uses `asyncio.get_event_loop()` where `asyncio.get_running_loop()` is the correct modern call (works today, deprecated spelling).
- The Asterisk Dockerfile pulls `asterisk-22-current.tar.gz` — not pinned to a specific patch version, so the image isn't fully reproducible across rebuilds.
- Everything here is dev/MVP-grade security: cleartext SIP passwords in `pjsip.conf`, self-signed TLS cert, no auth on the AudioSocket port beyond `127.0.0.1` binding. Fine for local use; don't expose this host to the internet as-is.
- `GEMINI_MODEL` (default in `gemini_session.py`) is a preview model ID that may have moved on — if calls to `8888` fail silently-but-now-logged, check `docker compose logs gemini-media-gateway` first; a bad model/API key shows up there as a real traceback.

## Digging deeper

- `CONTEXT.md` — glossary of project-specific terms (Extension, Webphone, Softphone, AudioSocket, Gemini Media Gateway, etc.)
- `docs/adr/` — one decision per file, each explaining a real trade-off that was considered
- `DOCS.md` — section-by-section reference to every config file and gateway module, plus a list of non-obvious gotchas, for anyone about to hand-edit something
