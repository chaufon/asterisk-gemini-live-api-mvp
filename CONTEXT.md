# Asterisk–Gemini Voice Bridge

An MVP interconnecting an Asterisk PBX with the Gemini Live API: two SIP softphone extensions can call each other, and a special extension routes the call to Gemini instead of a phone.

## Language

**Extension**:
A SIP identity a client registers as (e.g. `1001`, `1002`), or a special dialplan destination (e.g. `8888`) that routes to the Gemini Media Gateway instead of another endpoint.
_Avoid_: Line, DID

**Webphone**:
The browser-based WebRTC SIP client (Browser-Phone) registered as one of the two regular extensions, connected over `wss://` PJSIP transport with DTLS-SRTP media. The primary client for this project as of ADR-0005.
_Avoid_: Softphone (reserved for the desktop UDP client, still supported but no longer primary), webrtc client

**Softphone**:
A desktop SIP client (Linphone Desktop) registered as one of the two regular extensions, connected over plain UDP SIP/RTP (no WebRTC/TLS). Not the primary path; registration works, but call audio is currently broken because both endpoints mandate DTLS-SRTP (see ADR-0005).
_Avoid_: Webphone, client

**AudioSocket**:
The Asterisk dialplan application and TCP protocol used to stream raw call audio (8kHz, 16-bit signed PCM, mono, 20ms frames) to/from an external process. No RTP, no SDP, no codec negotiation.
_Avoid_: ExternalMedia (a different, RTP/ARI-based mechanism not used in this project)

**Gemini Media Gateway**:
The standalone Python (asyncio) service that terminates the AudioSocket TCP connection from Asterisk, resamples audio (8kHz⇄16kHz inbound, 24kHz⇄8kHz outbound), and streams it to/from the Gemini Live API over WebSocket.
_Avoid_: Bridge (ambiguous with Asterisk's own internal Bridge channel-mixing primitive), AI service
