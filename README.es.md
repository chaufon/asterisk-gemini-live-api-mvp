# Asterisk – Gemini Live API Voice Bridge

*[Read in English](README.md)*

Un MVP que conecta una PBX Asterisk dockerizada con la [Gemini Live API](https://ai.google.dev/gemini-api/docs/live-api). Dos extensiones SIP pueden llamarse entre sí directamente; una tercera extensión enruta el audio de la llamada hacia una conversación de voz en tiempo real con Gemini.

Empieza aquí para el *cómo*. Para el *por qué* de cada decisión, consulta `CONTEXT.md` (glosario) y `docs/adr/` (decisiones de arquitectura). Para una referencia detallada, sección por sección, de cada archivo de configuración y módulo — útil si vas a editar algo a mano — consulta `DOCS.md` (en inglés; aún no traducido salvo `DOCS.es.md`, ver más abajo).

## Arquitectura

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

Tres contenedores, conectados por `docker-compose.yml`:

- **`asterisk`** — Asterisk 22 puro, compilado desde el código fuente (ver "Por qué Asterisk se compila desde el código fuente" más abajo), `network_mode: host` para SIP/RTP. Configuración en `asterisk/conf/`.
- **`gemini-media-gateway`** — servicio en Python dentro de `gemini-media-gateway/`. Termina la conexión TCP AudioSocket de la extensión `8888`, resamplea el audio, y lo transmite hacia/desde Gemini mediante una sesión WebSocket.
- **`webphone`** — nginx sirviendo [Browser-Phone](https://github.com/InnovateAsterisk/Browser-Phone) como archivos estáticos, para llamar a `1001`/`1002` desde un navegador.

Todo está limitado a **localhost, en una sola máquina** — ver "Despliegue en otra máquina" más abajo para saber exactamente qué requiere y qué no requiere.

## Despliegue en otra máquina

Este MVP es agnóstico respecto a la arquitectura de CPU, número de núcleos y RAM — tanto Asterisk como el gateway son lo bastante ligeros para correr en hardware modesto, y nada aquí está ajustado a las especificaciones de una máquina en particular.

**No** es agnóstico respecto al sistema operativo del host. El único requisito estricto es:

- **Un host Docker con Linux** — bare metal, una VM Linux, o WSL2 con Docker Engine instalado directamente dentro de la distro (no solo la integración de Docker Desktop con Windows).

Esto es consecuencia directa de una decisión de diseño deliberada, no un descuido: el servicio `asterisk` corre con `network_mode: host` ([ADR-0004](docs/adr/0004-host-networking-for-asterisk-container.md)) en lugar de una red bridge con mapeo explícito de puertos, para evitar los problemas de discordancia de direcciones NAT/SDP que son la causa más común de audio unidireccional o nulo en Asterisk dockerizado. El networking de tipo host solo funciona como este proyecto necesita sobre un kernel Linux — Docker Desktop en macOS/Windows corre los contenedores dentro de una VM Linux y no expone el networking de host al contenedor de la misma manera, así que SIP/RTP no lo alcanzarían ahí.

Todo lo demás necesario para mudarse a otra máquina es lo habitual:

1. Instalar Docker Engine + el plugin de Docker Compose (cualquier versión razonablemente reciente).
2. Copiar este repositorio (git clone, tarball, lo que sea).
3. Seguir "Inicio rápido" más abajo — los mismos pasos sin importar la máquina.

Sin GPU, sin versión de kernel específica más allá de un Linux moderno, sin características de CPU fijadas. Lo único que depende del host es el requisito de networking Linux de arriba.

## Inicio rápido

```bash
cp .env.example .env
# edita .env: define GEMINI_API_KEY con una clave real de https://aistudio.google.com/apikey
docker compose up --build -d
docker compose ps   # los tres servicios deben mostrar "Up"
```

La primera compilación tarda unos minutos — la imagen de Asterisk se compila desde el código fuente (ver [ADR-0001](docs/adr/0001-plain-asterisk-over-freepbx.md) y "Por qué Asterisk se compila desde el código fuente" más abajo). Las siguientes compilaciones usan caché.

## Cómo llamar

Dos formas de llegar a las extensiones `1001`/`1002`:

**Webphone en el navegador** (vía principal, funcional, [ADR-0005](docs/adr/0005-browser-webphone-over-desktop-softphones.md)):
1. Visita `https://localhost:8089` una vez y acepta la advertencia del certificado autofirmado — si no, la conexión WebSocket falla en silencio.
2. Abre `http://localhost:8080` (dos veces, para las dos extensiones).
3. En la configuración de cada instancia: WebSocket Server `wss://localhost:8089/ws`, Domain `localhost`, Username `1001`/`1002`, Password `changeme1001`/`changeme1002`.

**Softphone de escritorio** (p. ej. Linphone Desktop, UDP simple) — **se registra, pero el audio de la llamada está roto actualmente.** Ambas extensiones exigen cifrado de medios DTLS-SRTP (`webrtc=yes` sin `media_encryption_optimistic`), algo que un cliente SIP/UDP simple no puede negociar. Ver [ADR-0005](docs/adr/0005-browser-webphone-over-desktop-softphones.md) y `DOCS.md` para la solución (agregar `media_encryption_optimistic=yes`). Por ahora, usa el webphone del navegador.

De cualquier forma (una vez que el audio funcione): llama de `1001` a `1002` para confirmar audio bidireccional, y luego llama a `8888` para hablar con Gemini.

## Operar la pila de servicios

**Iniciar / detener / reiniciar:**

```bash
docker compose up -d              # inicia los tres servicios (en segundo plano)
docker compose stop                # detiene los contenedores, sin eliminarlos (reinicio rápido después)
docker compose start               # los vuelve a iniciar
docker compose down                # detiene y elimina los contenedores
docker compose restart asterisk    # reinicia un servicio
```

Los archivos de configuración de `asterisk` están montados con bind mount,
pero los editores que guardan escribiendo-y-renombrando desconectan el
contenedor del archivo nuevo — `pjsip reload`/`dialplan reload` no verán el
cambio. Después de editar `pjsip.conf`/`extensions.conf`/`http.conf`, siempre
haz `docker compose restart asterisk` (ver el detalle sobre bind mounts en
`DOCS.md`/`DOCS.es.md` para saber por qué).

El código de `gemini-media-gateway` se copia dentro de la imagen al momento
de construirla, no está montado con bind mount — un simple `restart` vuelve
a correr la imagen *vieja*. Después de cambiar algo dentro de
`gemini-media-gateway/`, reconstrúyela:

```bash
docker compose up --build -d gemini-media-gateway
```

**Logs:**

```bash
docker compose logs -f asterisk               # un servicio, en modo seguimiento
docker compose logs -f gemini-media-gateway
docker compose logs -f                        # todos los servicios
```

**CLI de Asterisk:**

```bash
docker exec -it $(docker compose ps -q asterisk) asterisk -rvvv
```

Ejecuta esto en tu propia terminal (se necesita una TTY interactiva). Para un
solo comando sin adjuntar una consola:

```bash
docker exec $(docker compose ps -q asterisk) asterisk -rx "<comando>"
```

**Comandos útiles de la CLI, una vez dentro:**

```
pjsip show endpoints              # estado de registro de 1001/1002
pjsip show endpoint 1001          # configuración completa de una extensión, incl. media_encryption
dialplan show internal            # el dialplan cargado
core show channels                # llamadas activas en este momento
module show like codec_opus       # confirma que el traductor de Opus cargó
core show application AudioSocket # confirma que AudioSocket está registrado (ver "Por qué Asterisk se compila desde el código fuente")
```

**Interruptores de depuración/traza** (también comandos de la CLI; trazado
detallado de SIP/RTP para diagnosticar problemas de llamadas):

```
pjsip set logger on   # / off — trazado completo de mensajes SIP
rtp set debug on      # / off — trazado de paquetes RTP
core set verbose 3    # verbosidad de la consola (0 = silencioso)
```

Estos son interruptores solo en tiempo de ejecución — no se escribe nada en
ningún archivo de configuración, y todos se reinician la próxima vez que el
contenedor `asterisk` se reinicie.

## Estructura del proyecto

```
asterisk/
  Dockerfile              # compila Asterisk 22 desde el código fuente con AudioSocket habilitado
  conf/
    pjsip.conf             # extensiones 1001/1002 (UDP + WSS/WebRTC), transport-wss
    extensions.conf        # dialplan: llamada directa 1001↔1002, prueba de eco *43, 8888→AudioSocket
    http.conf               # el servidor HTTP integrado de Asterisk — es el que en realidad
                             # termina la conexión TLS de WSS (transport-wss en pjsip.conf
                             # solo declara "usar websocket"; ver los comentarios en ambos archivos)
webphone/
  Dockerfile               # nginx + archivos estáticos de Browser-Phone
gemini-media-gateway/
  gateway/
    protocol.py            # protocolo de cable de AudioSocket (codificación/decodificación de frames)
    resample.py            # resampleo PCM 8kHz ⇄ 16kHz/24kHz (con estado, continuo en fase)
    gemini_session.py       # envoltorio delgado sobre el SDK de la Live API de google-genai
    server.py               # el servidor TCP de AudioSocket que conecta todo
    main.py                 # punto de entrada: config desde el entorno, wiring, asyncio.run
  tests/                   # pytest + pytest-asyncio, un archivo por cada módulo de arriba
docs/
  adr/                     # decisiones de arquitectura y por qué se tomó cada una
CONTEXT.md                 # glosario del dominio — términos canónicos, qué evitar
DOCS.md                    # referencia sección por sección para edición manual
docker-compose.yml
.env.example
```

## Por qué Asterisk se compila desde el código fuente

El paquete `asterisk` de apt de Debian (cualquier versión reciente) no compila el módulo AudioSocket (`app_audiosocket`/`res_audiosocket`) — está excluido de la compilación del paquete de Debian. Esto **no es visible** en `dialplan show internal`, ya que Asterisk analiza el texto del dialplan sin resolver los nombres de las aplicaciones; solo falla al momento de la llamada con `No application 'AudioSocket'`. En su lugar, `asterisk/Dockerfile` compila Asterisk 22 desde `downloads.asterisk.org` con `menuselect --enable app_audiosocket --enable res_audiosocket --enable codec_opus`. El repositorio apt propio de Sangoma (`packages.asterisk.org`) es una alternativa posible, pero puede ser inalcanzable según restricciones de red/firewall — vale la pena probarlo si tienes problemas de red compilando desde el código fuente.

Si alguna vez cambias la imagen de Asterisk, verifica que AudioSocket no haya desaparecido de nuevo silenciosamente:
```bash
docker exec $(docker compose ps -q asterisk) asterisk -rx "core show application AudioSocket"
# debe mostrar una sinopsis real, NO "Your application(s) is (are) not registered"
```

## Pruebas

```bash
cd gemini-media-gateway
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -v
```

21 pruebas, todas unitarias/de integración puras contra fakes — ninguna necesita Docker ni una clave real de la API de Gemini.

## Limitaciones conocidas / próximos pasos

- **El audio del softphone de escritorio/UDP está roto actualmente** (ver "Cómo llamar" arriba) — ambas extensiones exigen DTLS-SRTP sin respaldo optimista, así que un cliente SIP/UDP simple se registra pero no obtiene audio utilizable. Solución: agregar `media_encryption_optimistic=yes` a ambas extensiones en `pjsip.conf` (ver [ADR-0005](docs/adr/0005-browser-webphone-over-desktop-softphones.md)).
- **Sin barge-in.** La señal `interrupted` de Gemini se ignora — si hablas encima de una respuesta, esta se reproduce completa en lugar de detenerse. Probablemente lo primero que notarás.
- **El fake de `gemini-media-gateway/tests/test_server.py`** todavía modela la vieja suposición de que la sesión "se queda abierta para siempre", en lugar del comportamiento real de `receive()` por turno del SDK, así que no da ninguna cobertura de la lógica de continuación multi-turno en `audio_frames()` (esa lógica sí está cubierta, pero solo a nivel unitario en `test_gemini_session.py`). Vale la pena arreglarlo si vuelves a tocar `server.py`.
- `server.py` usa `asyncio.get_event_loop()` cuando `asyncio.get_running_loop()` es la llamada moderna correcta (funciona hoy, pero es la forma obsoleta).
- El Dockerfile de Asterisk descarga `asterisk-22-current.tar.gz` — no está fijado a una versión de parche específica, así que la imagen no es completamente reproducible entre compilaciones.
- Todo aquí tiene un nivel de seguridad de desarrollo/MVP: contraseñas SIP en texto plano en `pjsip.conf`, certificado TLS autofirmado, sin autenticación en el puerto de AudioSocket más allá del binding a `127.0.0.1`. Está bien para uso local; no expongas este host a internet tal cual.
- `GEMINI_MODEL` (valor por defecto en `gemini_session.py`) es un ID de modelo preview que puede haber cambiado — si las llamadas a `8888` fallan en silencio pero quedan registradas, revisa primero `docker compose logs gemini-media-gateway`; una clave de API o modelo inválido aparece ahí como un traceback real.

## Para profundizar

- `CONTEXT.md` — glosario de términos específicos del proyecto (Extension, Webphone, Softphone, AudioSocket, Gemini Media Gateway, etc.)
- `docs/adr/` — una decisión por archivo, cada una explicando un trade-off real que se consideró
- `DOCS.md` / `DOCS.es.md` — referencia sección por sección de cada archivo de configuración y módulo del gateway, más una lista de detalles no obvios, para quien esté por editar algo a mano
