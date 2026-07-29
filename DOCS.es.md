# Referencia: estructura del proyecto, sección por sección

*[Read in English](DOCS.md)*

Este es el archivo a leer antes de editar algo a mano — explica qué hace en
realidad cada estrofa/sección/módulo, para que un cambio en un lugar no rompa
en silencio algo que no sabías que dependía de él. `README.md` es el
documento de introducción ("cómo corro esto"); `CONTEXT.md` y `docs/adr/` son
el glosario y el registro de decisiones ("qué significan estas palabras",
"por qué elegimos X en vez de Y"). Este archivo es el manual de
mantenimiento.

## `docker-compose.yml`

Tres servicios:

- **`gemini-media-gateway`** — construido desde `./gemini-media-gateway`.
  Vinculado a `127.0.0.1:8090:8090` (solo loopback — no accesible desde fuera
  del host). `GATEWAY_PORT` aquí **debe** coincidir con el puerto literal en
  la llamada `AudioSocket(...)` de `asterisk/conf/extensions.conf` — nada lo
  fuerza en tiempo de ejecución; un desajuste falla en silencio como un
  rechazo de conexión TCP al momento de la llamada, no como un error de
  parseo de configuración.
- **`asterisk`** — construido desde `./asterisk`, `network_mode: host` (ver
  [ADR-0004](docs/adr/0004-host-networking-for-asterisk-container.md) y la
  sección "Despliegue en otra máquina" del README). Tres archivos de
  configuración están montados como bind mount de solo lectura: `pjsip.conf`,
  `extensions.conf`, `http.conf`. `rtp.conf` **no** está montado ni
  personalizado — Asterisk corre con su propio valor por defecto generado
  (`make samples`), que usa el rango estándar de puertos RTP UDP
  10000–20000. Si alguna vez necesitas cambiar el rango de RTP, debes
  agregar un bind mount para `rtp.conf` — editarlo dentro del contenedor en
  ejecución no sobrevive a un reinicio.
- **`webphone`** — construido desde `./webphone`, vinculado a
  `127.0.0.1:8080:80` (solo loopback, acorde al alcance del MVP limitado a
  localhost).

**Detalle importante — bind mounts de un solo archivo y editores que
escriben-y-renombran:** las herramientas que editan un archivo con bind
mount escribiendo un archivo nuevo y renombrándolo sobre el original (así es
como guardan la mayoría de los editores, incluidas las herramientas de este
proyecto) desconectan el contenedor en ejecución del nuevo contenido — el
bind mount de Docker está atado al inode original, no a la ruta. `pjsip
reload` / `dialplan reload` dentro del contenedor no recogerá el cambio;
debes hacer `docker compose restart asterisk` (una parada/arranque real del
contenedor) para restablecer el mount contra el nuevo inode. Si una edición
de configuración "no surte efecto" a pesar de recargar, reinicia el
contenedor antes de asumir que el cambio en sí está mal.

## `asterisk/Dockerfile`

Compila Asterisk 22 desde el código fuente (no `apt install asterisk` — ver
"Por qué Asterisk se compila desde el código fuente" en el README). La línea
crítica:

```
menuselect/menuselect --enable app_audiosocket --enable res_audiosocket --enable codec_opus menuselect.makeopts
```

**Detalle importante — codec_opus no está habilitado por defecto aunque su
librería esté presente.** Que `libopus-dev`/`libopus0` estén instaladas vía
`install_prereq` **no** significa que menuselect habilite el módulo
traductor `codec_opus` — hay que activarlo explícitamente, o las llamadas
que envían/reciben Opus (que es lo que usa el webphone del navegador) fallan
con `Unable to find a codec translation path: (slin) -> (opus)` al momento
de la llamada, no al arrancar. Si alguna vez reconstruyes esta imagen desde
una base más limpia y pierdes esta bandera, ese es el síntoma a vigilar.

También genera el certificado TLS autofirmado para WSS en
`/etc/asterisk/keys/` al momento de construir la imagen (`openssl req -x509
... -days 365`). Es un certificado de 1 año — si el webphone deja de
conectar después de aproximadamente un año sin otros cambios de
configuración, esto es lo primero a revisar (`openssl x509 -in asterisk.crt
-noout -dates` dentro del contenedor).

## `asterisk/conf/pjsip.conf`

```
[transport-udp]      # transporte SIP simple, UDP 5060 — usado por softphones de escritorio
[transport-wss]       # transporte WebSocket sobre TLS, puerto 8089 — usado por el
                       # webphone del navegador. La terminación TLS en sí NO se
                       # configura aquí; ver http.conf más abajo.

[1001] / [1002]        type=endpoint
  context=internal      # contexto del dialplan al que entran las llamadas de esta extensión (extensions.conf)
  disallow=all
  allow=opus,ulaw,alaw   # opus necesita codec_opus (ver Dockerfile arriba) o las
                          # llamadas del webphone fallan al transcodificar
  auth=<n>-auth          # nombre de la sección de auth, abajo
  aors=<n>               # nombre de la sección AOR — ver el detalle sobre nombres abajo
  rtp_symmetric=yes       # confiar en la dirección/puerto de origen real desde donde
                           # llega el RTP, en vez de lo que declaró el SDP (amigable con NAT)
  force_rport=yes          # misma idea para la señalización SIP
  rewrite_contact=yes
  webrtc=yes                # atajo que activa un conjunto de requisitos WebRTC:
                             # ICE, rtcp_mux, y — importante — cifrado de medios
                             # DTLS-SRTP como OBLIGATORIO (media_encryption_optimistic
                             # vale false por defecto). Esto es lo que actualmente rompe
                             # el audio de los softphones de escritorio por UDP simple;
                             # ver la nota de "Limitación conocida" más abajo.
  dtls_auto_generate_cert=yes

[<n>-auth]              type=auth
  auth_type=userpass
  username=<n>
  password=changeme<n>    # texto plano en el repo — solo para desarrollo/MVP, ver README

[<n>]                   type=aor        # MISMO NOMBRE que la extensión, distinto `type=`
  max_contacts=1
  remove_existing=yes
```

**Detalle importante — los nombres de sección AOR no son arbitrarios.** El
registrador de Asterisk (`res_pjsip_registrar.c`) solo hace match del nombre
de un AOR contra las formas literales `username@domain`,
`username@domain_alias`, o simplemente `username` — nunca un sufijo
arbitrario. Una sección AOR llamada p. ej. `1001-aor` nunca será encontrada
para la extensión `1001`, produciendo `AOR '' not found for endpoint '1001'`
al momento de REGISTER. La solución es lo que se ve arriba: nombrar la
sección AOR de forma idéntica a la extensión (`[1001]` aparece dos veces en
el archivo, una por cada `type=`), no con un sufijo.

**Limitación conocida — DTLS-SRTP obligatorio rompe el camino del softphone
por UDP simple.** `webrtc=yes` sin `media_encryption_optimistic=yes`
significa que Asterisk exige DTLS-SRTP incluso para un cliente SIP/UDP que
no es WebRTC, el cual no puede negociarlo — el cliente se registra bien pero
nunca recibe audio real de vuelta. Verifica con `pjsip show endpoint 1002`:
`media_encryption: dtls` y `media_encryption_optimistic: false` confirman
que el cifrado obligatorio está activo. Esto no tiene relación con el
networking LAN-vs-localhost — ocurriría igual para un softphone de
escritorio marcando por UDP sobre localhost. La solución (ver
[ADR-0005](docs/adr/0005-browser-webphone-over-desktop-softphones.md)) es
agregar `media_encryption_optimistic=yes` a ambas extensiones, lo cual cae
de vuelta a RTP simple para clientes que no pueden hacer DTLS-SRTP,
manteniéndolo para los que sí pueden.

## `asterisk/conf/extensions.conf`

```
[general]
static=yes
writeprotect=no

[internal]
exten => 1001,1,Dial(PJSIP/1001,20)   # timbra a 1001 por 20s, luego cuelga
 same => n,Hangup()

exten => 1002,1,Dial(PJSIP/1002,20)   # lo mismo, para 1002

exten => *43,1,Answer()                # Echo() devuelve el propio audio del
 same => n,Echo()                       # llamante — una prueba de ida y vuelta
 same => n,Hangup()                     # de RTP puro, sin segunda parte ni
                                         # AudioSocket de por medio, usada para
                                         # aislar problemas de la ruta de medios
                                         # de problemas del gateway de Gemini

exten => 8888,1,Answer()
 same => n,AudioSocket(<uuid>,127.0.0.1:8090)  # <uuid> es un literal fijo — este
 same => n,Hangup()                             # MVP solo maneja una llamada a la
                                                  # vez en 8888, así que no hace
                                                  # falta unicidad por llamada. El
                                                  # puerto DEBE coincidir con
                                                  # GATEWAY_PORT en docker-compose.yml.
```

Si agregas más extensiones, van dentro de `[internal]` — ese es el único
contexto al que las extensiones PJSIP están configuradas para enrutar
(`context=internal` en `pjsip.conf`).

## `asterisk/conf/http.conf`

El servidor HTTP integrado de Asterisk. Es fácil pensar que no tiene
relación con SIP, pero en realidad es el que termina la conexión TLS de WSS
(señalización WebRTC) — `[transport-wss]` en `pjsip.conf` solo declara "este
transporte habla websocket"; el certificado, la clave privada y el puerto
TLS viven aquí:

```
bindport=8088              # puerto HTTP simple (sin TLS) — no lo usa el webphone
tlsenable=yes
tlsbindaddr=0.0.0.0:8089    # este es el puerto al que apunta la URL wss:// del webphone
tlscertfile / tlsprivatekey # generados por asterisk/Dockerfile al construir la imagen
```

**Detalle importante — los navegadores no ofrecen una excepción para
handshakes TLS de WebSocket fallidos.** Visitar `https://localhost:8089`
directamente una vez, y aceptar ahí la advertencia del certificado
autofirmado, es necesario antes de que la conexión
`wss://localhost:8089/ws` del webphone tenga éxito — un WebSocket que se
conecta directo a un certificado no confiable simplemente falla en silencio
(código de cierre 1006/1015) sin ninguna interfaz de excepción. Esta
excepción es por origen *y* por puerto: si alguna vez agregas otro origen
servido por HTTPS (p. ej. el propio webphone sirviéndose por HTTPS),
necesita su propia excepción por separado, incluso en el mismo perfil de
navegador.

## `gemini-media-gateway/gateway/`

- **`protocol.py`** — protocolo de cable de AudioSocket: un encabezado de 3
  bytes (1 byte de tipo, 2 bytes de longitud big-endian) + payload.
  `encode_frame`/`read_frame` son las únicas dos funciones que tocan el
  formato de cable; todo lo demás trabaja con `bytes` planos.
- **`resample.py`** — conversión de tasa de muestreo. AudioSocket es de
  8kHz; Gemini quiere 16kHz de entrada y produce 24kHz de salida. Ambas
  proporciones son enteros exactos (×2, ÷3), así que esto es aritmética
  simple con NumPy, no una librería de resampleo genérica.
  `Upsampler8kTo16k` y `Downsampler24kTo8k` son ambos **con estado** —
  arrastran contexto de interpolación/muestras sobrantes entre llamadas para
  que la salida se mantenga continua en fase a través de los límites de
  frame de 20ms de AudioSocket. No instancies uno nuevo por frame; una
  instancia por llamada, durante toda la vida de esa llamada.
- **`gemini_session.py`** — envuelve el SDK de `google-genai` detrás de una
  interfaz pequeña (`GeminiVoiceSession`) para que `server.py` no dependa
  directamente de las formas de respuesta del SDK, y para que las pruebas
  puedan inyectar una sesión falsa. `audio_frames()` recorre en bucle
  `session.receive()` (que el SDK termina después de cada `turn_complete`)
  para que una conversación de varios turnos no se detenga después de la
  primera respuesta de Gemini. No "simplifiques" esto a un solo `async
  for` — el SDK realmente termina `receive()` después de cada turno, así
  que quitar el bucle trunca cualquier conversación después de la primera
  respuesta de Gemini.
- **`server.py`** — el servidor TCP de AudioSocket. Una conexión TCP = una
  llamada; dos tareas concurrentes por conexión llevan el audio en cada
  dirección. La dirección llamante→Gemini
  (`_stream_caller_audio_to_gemini`) es un relevo directo. La dirección
  Gemini→llamante (`_stream_gemini_audio_to_caller`) **ritma la salida a un
  frame cada 20ms** en lugar de escribir tan rápido como llegan los chunks —
  Gemini puede entregar una respuesta de varios segundos como una ráfaga
  instantánea, lo cual inundaría el jitter buffer de Asterisk y produciría
  audio cortado/distorsionado si se escribe sin ritmo. Si la reproducción se
  atrasa, el reloj se reinicia al momento actual en vez de acelerar para
  ponerse al día.
- **`main.py`** — punto de entrada. `load_config()` lee `GEMINI_API_KEY`
  (obligatoria, lanza `ConfigError` si falta), `GEMINI_MODEL`,
  `GATEWAY_HOST`, `GATEWAY_PORT` desde el entorno (ver `.env.example`).

## Detalles no obvios, todos en un solo lugar

- **Desconexión de inode en bind mounts** (ver la sección de
  `docker-compose.yml` arriba) — reinicia el contenedor, no solo recargues,
  después de editar un archivo de configuración con bind mount.
- **Nombres de sección AOR** (ver la sección de `pjsip.conf` arriba) — deben
  coincidir exactamente con el nombre de la extensión, sin sufijo.
- **`codec_opus` no está activo por defecto** (ver la sección de Dockerfile
  arriba) — debe habilitarse explícitamente en menuselect aunque la librería
  esté instalada.
- **Excepción TLS por origen/puerto** (ver la sección de `http.conf` arriba)
  — los navegadores no la ofrecen automáticamente para handshakes TLS de
  WebSocket fallidos.
- **DTLS-SRTP obligatorio rompe clientes que no son WebRTC** (ver la sección
  de `pjsip.conf` arriba) — actualmente afecta el camino del softphone de
  escritorio/UDP; no tiene relación con LAN vs. localhost.
- **`GATEWAY_PORT` está duplicado, no compartido**, entre
  `docker-compose.yml` y el puerto literal en la llamada `AudioSocket(...)`
  de `extensions.conf` — cambiar uno sin el otro rompe la extensión `8888`
  sin error en tiempo de configuración, solo una falla de conexión en tiempo
  de ejecución.
