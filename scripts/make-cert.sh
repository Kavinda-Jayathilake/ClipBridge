#!/usr/bin/env bash
# Issue a TLS certificate for this laptop's current addresses, signed by the local mkcert CA.
set -euo pipefail

CERT_DIR="$HOME/.config/clipbridge/certs"
mkdir -p "$CERT_DIR"
chmod 700 "$CERT_DIR"

# 'uname -n' is the host name and is always installed (the 'hostname' command is not).
HOST="$(uname -n)"
IPS=$(ip -4 -o addr show scope global | awk '{print $4}' | cut -d/ -f1)

echo "Issuing certificate for: localhost 127.0.0.1 ::1 $HOST $HOST.local $IPS"
mkcert -cert-file "$CERT_DIR/server.pem" -key-file "$CERT_DIR/server-key.pem" \
    localhost 127.0.0.1 ::1 "$HOST" "$HOST.local" $IPS

chmod 600 "$CERT_DIR/server-key.pem"

# The CA's PUBLIC certificate, served at /api/v1/ca. Never copy rootCA-key.pem.
cp "$(mkcert -CAROOT)/rootCA.pem" "$CERT_DIR/ca.pem"
chmod 644 "$CERT_DIR/ca.pem"

echo "Done. Files are in $CERT_DIR"
