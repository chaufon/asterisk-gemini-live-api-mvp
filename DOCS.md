# Reference: project structure, section by section

*[Leer en español](DOCS.es.md)*

This is the file to read before hand-editing anything — it explains what each
stanza/section/module actually does, so a change in one place doesn't quietly
break something you didn't know depended on it. `README.md` is the onboarding
doc ("how do I run this"); `CONTEXT.md` and `docs/adr/` are the glossary and
decision log ("what do these words mean", "why did we choose X over Y"). This
file is the maintenance manual.

## `docker-compose.yml`

Three services:

- **`gemini-media-gateway`** — built from `./gemini-media-gateway`. Bound to
  `127.0.0.1:8090:8090` (loopback-only — not reachable from outside the host).
  `GATEWAY_PORT` here **must** match the port literal in
  `asterisk/conf/extensions.conf`'s `AudioSocket(...)` call — nothing enforces
  this at runtime; a mismatch fails silently as a TCP connection refusal at
  call time, not a config-parse error.
- **`asterisk`** — built from `./asterisk`, `network_mode: host` (see
  [ADR-0004](docs/adr/0004-host-networking-for-asterisk-container.md) and
  README's "Deploying on another machine"). Three config files are bind-mounted
  read-only: `pjsip.conf`, `extensions.conf`, `http.conf`. `rtp.conf` is
  **not** bind-mounted or customized — Asterisk runs with its own generated
  default (`make samples`), which uses the standard 10000–20000 UDP RTP port
  range. If you ever need to change the RTP range, you must add a bind mount
  for `rtp.conf` — editing it inside the running container won't survive a
  restart.
- **`webphone`** — built from `./webphone`, bound to `127.0.0.1:8080:80`
  (loopback-only, matching the localhost-only MVP scope).

**Gotcha — single-file bind mounts and editors that write-then-rename:**
Tools that edit a bind-mounted file by writing a new file and renaming it over
the original (this is how most editors, including this project's own tooling,
save files) detach the running container from the new content — Docker's bind
mount is attached to the original inode, not the path. `pjsip reload` /
`dialplan reload` inside the container will not pick up the change; you must
`docker compose restart asterisk` (a real container stop/start) to
re-establish the mount against the new inode. If a config edit "isn't taking
effect" despite reloading, restart the container before assuming the change
itself is wrong.

## `asterisk/Dockerfile`

Builds Asterisk 22 from source (not `apt install asterisk` — see README's "Why
Asterisk is built from source"). The critical line:

```
menuselect/menuselect --enable app_audiosocket --enable res_audiosocket --enable codec_opus menuselect.makeopts
```

**Gotcha — codec_opus is not enabled by default even when its library is
present.** `libopus-dev`/`libopus0` being installed via `install_prereq` does
**not** mean menuselect enables the `codec_opus` translator module — it has to
be explicitly turned on, or calls placing/receiving Opus (which the browser
webphone uses) fail with `Unable to find a codec translation path: (slin) ->
(opus)` at call time, not at startup. If you ever rebuild this image from a
cleaner base and lose this flag, that's the symptom to watch for.

Also generates the self-signed TLS cert for WSS at `/etc/asterisk/keys/` at
build time (`openssl req -x509 ... -days 365`). It's a 1-year cert — if the
webphone stops connecting after roughly a year with no other config changes,
this is the first thing to check (`openssl x509 -in asterisk.crt -noout -dates`
inside the container).

## `asterisk/conf/pjsip.conf`

```
[transport-udp]      # plain SIP transport, UDP 5060 — used by desktop softphones
[transport-wss]       # WebSocket-over-TLS transport, port 8089 — used by the browser
                       # webphone. The TLS termination itself is NOT configured here;
                       # see http.conf below.

[1001] / [1002]        type=endpoint
  context=internal      # dialplan context this endpoint's calls enter (extensions.conf)
  disallow=all
  allow=opus,ulaw,alaw   # opus needs codec_opus (see Dockerfile above) or calls
                          # from the webphone fail to transcode
  auth=<n>-auth          # auth section name, below
  aors=<n>               # AOR section name — see naming gotcha below
  rtp_symmetric=yes       # trust the source address/port RTP actually arrives from,
                           # rather than what SDP claimed (NAT-friendly)
  force_rport=yes          # same idea for SIP signaling
  rewrite_contact=yes
  webrtc=yes                # shorthand that turns on a bundle of WebRTC requirements:
                             # ICE, rtcp_mux, and — importantly — DTLS-SRTP media
                             # encryption as MANDATORY (media_encryption_optimistic
                             # defaults to false). This is what currently breaks
                             # audio for plain-UDP desktop softphones; see the
                             # "Known limitation" note below.
  dtls_auto_generate_cert=yes

[<n>-auth]              type=auth
  auth_type=userpass
  username=<n>
  password=changeme<n>    # cleartext in the repo — dev/MVP-grade only, see README

[<n>]                   type=aor        # SAME NAME as the endpoint, different `type=`
  max_contacts=1
  remove_existing=yes
```

**Gotcha — AOR section names are not arbitrary.** Asterisk's registrar
(`res_pjsip_registrar.c`) only matches an AOR name against the literal forms
`username@domain`, `username@domain_alias`, or plain `username` — never an
arbitrary suffix. An AOR section named e.g. `1001-aor` will never be found for
endpoint `1001`, producing `AOR '' not found for endpoint '1001'` at REGISTER
time. The fix is what you see above: name the AOR section identically to the
endpoint (`[1001]` appears twice in the file, once per `type=`), not with a
suffix.

**Known limitation — mandatory DTLS-SRTP breaks the plain-UDP softphone
path.** `webrtc=yes` with no `media_encryption_optimistic=yes` means Asterisk
requires DTLS-SRTP even for a non-WebRTC SIP/UDP client, which cannot
negotiate it — the client registers fine but never receives real media back.
Verify with `pjsip show endpoint 1002`: `media_encryption: dtls` and
`media_encryption_optimistic: false` confirm mandatory encryption is active.
This is unrelated to LAN-vs-localhost networking — it would occur for a
desktop softphone dialing in over localhost UDP too. The fix (see
[ADR-0005](docs/adr/0005-browser-webphone-over-desktop-softphones.md)) is to
add `media_encryption_optimistic=yes` to both endpoints, which falls back to
plain RTP for clients that can't do DTLS-SRTP while still using it for those
that can.

## `asterisk/conf/extensions.conf`

```
[general]
static=yes
writeprotect=no

[internal]
exten => 1001,1,Dial(PJSIP/1001,20)   # ring 1001 for 20s, then hang up
 same => n,Hangup()

exten => 1002,1,Dial(PJSIP/1002,20)   # same, for 1002

exten => *43,1,Answer()                # Echo() loops the caller's own audio
 same => n,Echo()                       # straight back — a bare RTP round-trip
 same => n,Hangup()                     # test with no second party or AudioSocket
                                         # involved, used to isolate media-path
                                         # issues from Gemini-gateway issues

exten => 8888,1,Answer()
 same => n,AudioSocket(<uuid>,127.0.0.1:8090)  # <uuid> is a fixed literal — this
 same => n,Hangup()                             # MVP only handles one call on 8888
                                                  # at a time, so per-call uniqueness
                                                  # isn't needed. The port MUST match
                                                  # GATEWAY_PORT in docker-compose.yml.
```

If you add more extensions, they go inside `[internal]` — that's the only
context PJSIP endpoints are configured to route into (`context=internal` in
`pjsip.conf`).

## `asterisk/conf/http.conf`

Asterisk's built-in HTTP server. This is easy to misread as unrelated to SIP,
but it's what actually terminates the WSS (WebRTC signaling) TLS connection —
`pjsip.conf`'s `[transport-wss]` only declares "this transport speaks
websocket"; the cert, private key, and TLS port live here:

```
bindport=8088              # plain (non-TLS) HTTP port — not used by the webphone
tlsenable=yes
tlsbindaddr=0.0.0.0:8089    # this is the port the webphone's wss:// URL points at
tlscertfile / tlsprivatekey # generated by asterisk/Dockerfile at build time
```

**Gotcha — browsers don't offer a click-through for failed WebSocket TLS
handshakes.** Visiting `https://localhost:8089` directly once, and accepting
the self-signed cert warning there, is required before the webphone's
`wss://localhost:8089/ws` connection will succeed — a WebSocket connecting
straight to an untrusted cert just fails silently (close code 1006/1015) with
no exception UI. This exception is per-origin *and* per-port: if you ever add
another HTTPS-served origin (e.g. the webphone serving itself over HTTPS), it
needs its own separate click-through, even in the same browser profile.

## `gemini-media-gateway/gateway/`

- **`protocol.py`** — AudioSocket wire protocol: a 3-byte header (1-byte kind,
  2-byte big-endian length) + payload. `encode_frame`/`read_frame` are the
  only two functions that touch the wire format; everything else works in
  plain `bytes`.
- **`resample.py`** — sample-rate conversion. AudioSocket is 8kHz; Gemini
  wants 16kHz in and produces 24kHz out. Both ratios are exact integers (×2,
  ÷3), so this is plain NumPy arithmetic, not a general resampling library.
  `Upsampler8kTo16k` and `Downsampler24kTo8k` are both **stateful** —
  carrying interpolation context/leftover samples across calls so the output
  stays phase-continuous across AudioSocket's 20ms frame boundaries. Don't
  instantiate a new one per frame; one instance per call, for the life of
  that call.
- **`gemini_session.py`** — wraps the `google-genai` SDK behind a small
  interface (`GeminiVoiceSession`) so `server.py` doesn't depend on SDK
  response shapes directly, and so tests can inject a fake session.
  `audio_frames()` loops `session.receive()` (which the SDK ends after every
  `turn_complete`) so a multi-turn conversation doesn't stop after Gemini's
  first reply. Don't "simplify" this to a single `async for` — the SDK
  genuinely ends `receive()` after each turn, so removing the loop truncates
  any conversation after Gemini's first reply.
- **`server.py`** — the AudioSocket TCP server. One TCP connection = one call;
  two concurrent tasks per connection carry audio each direction. The
  caller→Gemini direction (`_stream_caller_audio_to_gemini`) is a straight
  relay. The Gemini→caller direction
  (`_stream_gemini_audio_to_caller`) **paces output to one frame per 20ms**
  rather than writing as fast as chunks arrive — Gemini can deliver a
  multi-second reply as an instant burst, which would flood Asterisk's jitter
  buffer and produce clipped/garbled audio if written unpaced. If playback
  falls behind, the clock resets to now rather than bursting to catch up.
- **`main.py`** — entrypoint. `load_config()` reads `GEMINI_API_KEY`
  (required, raises `ConfigError` if missing), `GEMINI_MODEL`, `GATEWAY_HOST`,
  `GATEWAY_PORT` from the environment (see `.env.example`).

## Non-obvious gotchas, all in one place

- **Bind-mount inode detachment** (see `docker-compose.yml` section above) —
  restart the container, don't just reload, after editing a bind-mounted
  config file.
- **AOR section naming** (see `pjsip.conf` section above) — must match the
  endpoint name exactly, no suffix.
- **`codec_opus` isn't on by default** (see `Dockerfile` section above) — must
  be explicitly enabled in menuselect even with the library installed.
- **Per-origin/per-port TLS click-through** (see `http.conf` section above) —
  browsers don't offer this for failed WebSocket TLS handshakes automatically.
- **Mandatory DTLS-SRTP breaks non-WebRTC clients** (see `pjsip.conf` section
  above) — currently affects the desktop/UDP softphone path; unrelated to
  LAN vs. localhost.
- **`GATEWAY_PORT` is duplicated, not shared**, between `docker-compose.yml`
  and the literal port in `extensions.conf`'s `AudioSocket(...)` call —
  changing one without the other breaks extension `8888` with no config-time
  error, only a runtime connection failure.
