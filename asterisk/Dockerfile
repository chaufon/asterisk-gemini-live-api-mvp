FROM debian:bullseye-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential wget ca-certificates tar sudo openssl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /usr/src
RUN wget -q https://downloads.asterisk.org/pub/telephony/asterisk/asterisk-22-current.tar.gz \
    && tar xzf asterisk-22-current.tar.gz \
    && rm asterisk-22-current.tar.gz \
    && mv asterisk-22.* asterisk-src

WORKDIR /usr/src/asterisk-src
RUN apt-get update \
    && contrib/scripts/install_prereq install \
    && rm -rf /var/lib/apt/lists/* \
    && ./configure \
    && make menuselect.makeopts \
    && menuselect/menuselect --enable app_audiosocket --enable res_audiosocket --enable codec_opus menuselect.makeopts \
    && make -j"$(nproc)" \
    && make install \
    && make samples \
    && make config

# Self-signed cert for the WSS (WebRTC signaling) transport. Browsers will
# show a one-time security warning for it (see docs/adr/0005) — click through
# once by visiting https://<host>:8089 directly before the webphone connects.
RUN mkdir -p /etc/asterisk/keys \
    && openssl req -x509 -newkey rsa:2048 -nodes \
        -keyout /etc/asterisk/keys/asterisk.key \
        -out /etc/asterisk/keys/asterisk.crt \
        -days 365 -subj "/CN=localhost"

CMD ["asterisk", "-f", "-vvv"]
