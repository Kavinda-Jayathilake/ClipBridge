#!/usr/bin/env bash
# ClipBridge uninstaller: undoes scripts/install.sh.
#
# Always removed (after one confirmation): the three systemd user services, the
# 'clipbridge' command and the two Python environments.
# Asked separately, default No: settings and certificates, history and paired
# devices, and the mkcert certificate authority.
# Never removed: system packages and this folder.
#
# Run it as your normal user:   scripts/uninstall.sh
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_DIR="$HOME/.config/systemd/user"
UNITS=(clipbridge-server clipbridge-watcher clipbridge-receiver)
LINK="$HOME/.local/bin/clipbridge"

say() { printf '\n==> %s\n' "$*"; }
die() { printf '\nError: %s\n' "$*" >&2; exit 1; }
ask() {
    local answer=""
    read -r -p "$1 [y/N] " answer || true
    [[ "$answer" =~ ^[Yy]$ ]]
}

[[ $EUID -ne 0 ]] || die "run this as your normal user, not as root."
[[ -f "$REPO/server/main.py" && -f "$REPO/client/post.py" ]] \
    || die "cannot find the ClipBridge files next to this script (looked in $REPO)."

echo "This stops ClipBridge and removes its services, the 'clipbridge' command"
echo "and the Python environments in $REPO."
ask "Uninstall ClipBridge?" || die "stopped. Nothing was changed."

# ---------------------------------------------------------------- services
say "Services"
if command -v systemctl >/dev/null 2>&1; then
    for unit in "${UNITS[@]}"; do
        systemctl --user disable --now "$unit" >/dev/null 2>&1 || true
    done
fi
for unit in "${UNITS[@]}"; do
    rm -f "$UNIT_DIR/$unit.service"
done
if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload || true
    systemctl --user reset-failed "${UNITS[@]}" >/dev/null 2>&1 || true
fi
echo "Services removed."

# ---------------------------------------------------------------- command and environments
say "Command and Python environments"
# Only remove the link if it points into this copy of ClipBridge.
if [[ -L "$LINK" && "$(readlink "$LINK")" == "$REPO/scripts/clipbridge" ]]; then
    rm -f "$LINK"
    echo "Removed $LINK"
fi
rm -rf "$REPO/server/.venv" "$REPO/client/.venv"
find "$REPO/server" "$REPO/client" -name __pycache__ -type d -prune -exec rm -rf {} +
rm -rf "$HOME/.cache/clipbridge"
echo "Removed the Python environments and caches."

# ---------------------------------------------------------------- personal data
say "Your data"
if ask "Delete the clipboard history, stored images and paired devices?"; then
    rm -f "$REPO/server/clipbridge.db" "$REPO/server/clipbridge.db-journal"
    rm -rf "$REPO/server/data"
    echo "Deleted."
else
    echo "Kept in $REPO/server"
fi
if ask "Delete the settings and server certificates (~/.config/clipbridge)?"; then
    rm -rf "$HOME/.config/clipbridge"
    echo "Deleted."
else
    echo "Kept in $HOME/.config/clipbridge"
fi

# ---------------------------------------------------------------- certificate authority
say "Certificate authority"
if command -v mkcert >/dev/null 2>&1; then
    echo "The mkcert CA may also be used by other projects on this laptop."
    if ask "Remove it from this laptop's trust stores (mkcert -uninstall)?"; then
        caroot="$(mkcert -CAROOT)"
        if mkcert -uninstall; then
            echo "The CA is no longer trusted."
            echo "Its files, including the private key, are still in $caroot"
            if ask "Delete them too? Certificates made with this CA cannot be renewed"; then
                rm -f "$caroot/rootCA.pem" "$caroot/rootCA-key.pem"
                echo "Deleted."
            fi
        else
            echo "mkcert -uninstall failed; the CA was left in place."
        fi
    else
        echo "Kept."
    fi
else
    echo "mkcert is not installed; nothing to do."
fi

say "Done"
echo "System packages (wl-clipboard, mkcert, nss, python) were left installed."
echo "On the tablet or phone, uninstall the app (and remove the CA certificate"
echo "if you installed it by hand for the browser page)."
echo "The folder $REPO was not deleted."
