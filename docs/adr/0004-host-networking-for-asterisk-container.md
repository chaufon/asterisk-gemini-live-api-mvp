# Host networking for the Asterisk container

The Asterisk container runs with `network_mode: host` rather than a bridge network with explicit RTP port-range mapping. Dockerized Asterisk's most common failure mode is one-way or no audio caused by NAT/SDP address mismatches between the container's internal address and the mapped external ports. Since this MVP runs entirely on a single machine, host networking sidesteps that entire problem with no real downside for that scope.

One real downside: `network_mode: host` only works on a Linux Docker host. Docker Desktop on macOS/Windows runs containers inside a Linux VM and does not expose host networking to the container the same way, so SIP/RTP would not reach it there. This MVP's deployment target is therefore a Linux Docker host (bare metal, VM, or WSL2) — see `README.md`.
