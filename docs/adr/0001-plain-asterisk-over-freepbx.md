# Plain Asterisk instead of FreePBX

The MVP only needs two regular extensions and one special extension, configured via `pjsip.conf`/`extensions.conf`. FreePBX's GUI, database-backed configuration, and module ecosystem (MariaDB, Apache, module manager) add real setup and iteration overhead that buys nothing at this scale. We run plain Asterisk, built from source in a custom Debian-based Dockerfile (see `DOCS.md` for why apt's package isn't used instead), with config files bind-mounted from the host for fast iteration.
