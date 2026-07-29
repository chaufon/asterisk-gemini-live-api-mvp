---
status: superseded by ADR-0005
---

# Desktop SIP softphones instead of a browser WebRTC webphone

The two regular extensions use Linphone Desktop over plain UDP SIP/RTP, rather than a browser-based WebRTC webphone (e.g. Browser-Phone). A WebRTC webphone requires `wss://` transport with a trusted TLS certificate, DTLS-SRTP media encryption, and a secure browser context — none of which has anything to do with validating the Asterisk↔Gemini integration, which is the actual point of this MVP. This can be revisited with a WebRTC client later if a browser-based demo becomes a requirement.
