#!/usr/bin/env bash
# ClipBridge uninstaller: a few simple questions, and nothing is removed unless you answer y.
# Pressing Enter means "no".
#
# Run it as your normal user:   scripts/uninstall.sh
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_DIR="$HOME/.config/systemd/user"
CONF_DIR="$HOME/.config/clipbridge"
LINK="$HOME/.local/bin/clipbridge"
UNITS=(clipbridge-server clipbridge-watcher clipbridge-receiver)

ask() {
    local answer
    read -r -p "$1 [y/N] " answer || return 1
    [[ "$answer" =~ ^[Yy]$ ]]
}

# Remove paths. Prints a message only when something goes wrong; returns the result.
remove() {
    rm -rf -- "$@"
}

result() {   # $1 = exit code of the removal(s)
    if [[ "$1" -eq 0 ]]; then
        echo "Done."
    else
        echo "Something could not be removed (see the message above)."
    fi
}

stop_clipbridge() {
    systemctl --user stop "${UNITS[@]}" >/dev/null 2>&1
}

[[ $EUID -ne 0 ]] || { echo "Error: run this as your normal user, not as root." >&2; exit 1; }
[[ -f "$REPO/server/main.py" && -d "$REPO/client" ]] \
    || { echo "Error: cannot find the ClipBridge files next to this script." >&2; exit 1; }

echo "This removes ClipBridge from this laptop. You will be asked four simple questions."
echo "Press Enter to answer No: nothing is removed unless you type y."

# ---------------------------------------------------------------- 1. the program parts
echo
echo "1) ClipBridge's program parts"
echo "   This stops ClipBridge and removes its background services, the 'clipbridge'"
echo "   command and the files the installer set up. The installer can add them again."
if ask "   Remove them?"; then
    rc=0
    stop_clipbridge
    systemctl --user disable "${UNITS[@]}" >/dev/null 2>&1
    files=()
    for u in "${UNITS[@]}"; do files+=("$UNIT_DIR/$u.service"); done
    remove "${files[@]}" || rc=1
    systemctl --user daemon-reload >/dev/null 2>&1
    # Only remove the command if it belongs to this ClipBridge folder.
    if [[ -L "$LINK" && "$(readlink -f "$LINK")" == "$(readlink -f "$REPO/scripts/clipbridge")" ]]; then
        remove "$LINK" || rc=1
    fi
    for d in "$REPO/server/.venv" "$REPO/client/.venv"; do
        [[ -d "$d" ]] && { remove "$d" || rc=1; }
    done
    result "$rc"
else
    echo "   Kept."
fi

# ---------------------------------------------------------------- 2. what was copied
echo
echo "2) Everything you copied through ClipBridge"
echo "   This is the clipboard history (up to 50 items, text and pictures, which may include"
echo "   passwords) and the list of paired phones and tablets. They would have to be paired again."
data=()
for f in "$REPO"/server/clipbridge.db "$REPO"/server/clipbridge.db-*; do [[ -e "$f" ]] && data+=("$f"); done
[[ -d "$REPO/server/data" ]] && data+=("$REPO/server/data")
if (( ${#data[@]} == 0 )); then
    echo "   There is nothing to delete."
elif ask "   Delete it?"; then
    stop_clipbridge   # the database must not be in use
    remove "${data[@]}"; result $?
else
    echo "   Kept."
fi

# ---------------------------------------------------------------- 3. this laptop's login and certificate
echo
echo "3) This laptop's saved login and certificate files"
echo "   These are made again when ClipBridge is installed."
if [[ ! -e "$CONF_DIR/client.json" && ! -d "$CONF_DIR/certs" ]]; then
    echo "   There is nothing to remove."
elif ask "   Remove them?"; then
    stop_clipbridge
    rc=0
    remove "$CONF_DIR/client.json" "$CONF_DIR/certs" || rc=1
    rmdir "$CONF_DIR" 2>/dev/null
    result "$rc"
else
    echo "   Kept."
fi

# ---------------------------------------------------------------- 4. the security key
echo
echo "4) The security key ClipBridge created (made with a tool called mkcert)"
if ! command -v mkcert >/dev/null 2>&1; then
    echo "   mkcert is not installed, so there is nothing to remove."
else
    CAROOT="$(mkcert -CAROOT 2>/dev/null)"
    if [[ ! -f "$CAROOT/rootCA.pem" ]]; then
        echo "   There is nothing to remove."
    else
        echo "   Your phones and tablets use it to trust this laptop."
        echo "   Answer No if you also use mkcert for other projects: they would lose it too."
        if ask "   Remove it?"; then
            echo
            echo "   This permanently deletes the key. Every phone or tablet paired with this laptop"
            echo "   will stop working until it is paired again."
            if ask "   Are you sure?"; then
                echo "   (Your password may be asked, to stop this laptop trusting the key.)"
                mkcert -uninstall
                remove "$CAROOT"; result $?
            else
                echo "   Kept."
            fi
        else
            echo "   Kept."
        fi
    fi
fi

echo
echo "Finished."
echo "Not removed: programs installed with your package manager (such as wl-clipboard"
echo "and mkcert), and the folder $REPO."
echo "On a phone or tablet: open the ClipBridge app, tap 'Forget this device', then uninstall the app."
