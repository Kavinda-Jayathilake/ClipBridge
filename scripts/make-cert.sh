#!/usr/bin/env bash
# Issue a TLS certificate for this laptop's current addresses, signed by the local mkcert CA.
set -euo pipefail

CERT_DIR="$HOME/.config/clipbridge/certs"
mkdir -p "$CERT_DIR"
chmod 700 "$CERT_DIR"

IPS=$(ip -4 -o addr show scope global | awk '{print $4}' | cut -d/ -f1)

echo "Issuing certificate for: localhost 127.0.0.1 ::1 $(hostname) $IPS"
mkcert -cert-file "$CERT_DIR/server.pem" -key-file "$CERT_DIR/server-key.pem" \
    localhost 127.0.0.1 ::1 "$(hostname)" $IPS

chmod 600 "$CERT_DIR/server-key.pem"
echo "Done. Files are in $CERT_DIR"
