#!/bin/sh
set -eu
python /app/scripts/semear_cliente.py
chown brm:brm /data
exec setpriv --reuid=10001 --regid=10001 --clear-groups "$@"
