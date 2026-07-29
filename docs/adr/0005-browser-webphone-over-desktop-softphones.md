# Browser WebRTC webphone instead of desktop SIP softphones

Supersedes [ADR-0002](./0002-desktop-softphones-over-webrtc-webphone.md). The two
regular extensions now use [Browser-Phone](https://github.com/InnovateAsterisk/Browser-Phone)
(a static HTML/JS WebRTC SIP client) over a `wss://` PJSIP transport, instead of
Linphone Desktop over plain UDP. This reintroduces the TLS/WebRTC setup cost
ADR-0002 deliberately avoided, but the project owner decided the local-browser
experience is worth it now that the Asterisk↔Gemini integration itself is
already validated. The TLS certificate is self-signed (openssl, generated at
image build time) rather than a locally-trusted CA like mkcert — simplest to
set up, at the cost of a one-time browser security-exception click-through per
browser/machine. The existing UDP transport and desktop-softphone path are left
in place rather than removed, on the assumption that keeping both costs nothing.

**Known limitation:** both endpoints have `webrtc=yes` with no
`media_encryption_optimistic`, which mandates DTLS-SRTP media encryption. A
plain SIP/UDP client (e.g. Linphone Desktop) can still register, but cannot
negotiate DTLS-SRTP, so call audio is one-way or silent for that path. See
`DOCS.md` for details. Adding `media_encryption_optimistic=yes` to both
endpoints would fix this — it falls back to plain RTP for clients that can't
do DTLS-SRTP — without affecting the localhost-only scope, since that setting
is unrelated to network reachability.
