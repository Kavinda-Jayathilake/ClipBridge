#!/usr/bin/env bash
# ClipBridge laptop installer (Arch and Fedora).
#
# Step 1: check the system, install the packages it needs, and build the two
#         Python environments.
# Step 2: create the private certificate authority (CA) and the server certificate.
# Step 3: install the systemd user services (not enabled at login) and the
#         'clipbridge' command (start, stop, status, pair, ...).
# Step 4: pair this laptop's own client (no code to type).
#
# It changes nothing outside this folder and ~/.config/clipbridge except the
# packages and the CA trust you approve.
#
# Run it as your normal user:   scripts/install.sh
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OS_RELEASE="${OS_RELEASE:-/etc/os-release}"   # only changed by tests

say() { printf '\n==> %s\n' "$*"; }
die() { printf '\nError: %s\n' "$*" >&2; exit 1; }
ask() {
    local answer
    read -r -p "$1 [y/N] " answer
    [[ "$answer" =~ ^[Yy]$ ]]
}

[[ $EUID -ne 0 ]] || die "run this as your normal user, not as root (it asks for sudo only for packages)."
[[ -f "$REPO/server/main.py" && -f "$REPO/client/post.py" ]] \
    || die "cannot find the ClipBridge files next to this script (looked in $REPO)."

# ---------------------------------------------------------------- 1. which system?
say "Checking the system"
[[ -r "$OS_RELEASE" ]] || die "cannot read $OS_RELEASE, so I cannot tell which system this is."
# shellcheck disable=SC1090
. "$OS_RELEASE"

FAMILY=""
case " ${ID:-} ${ID_LIKE:-} " in
    *" arch "*)   FAMILY="arch" ;;
    *" fedora "*) FAMILY="fedora" ;;
esac
if [[ -z "$FAMILY" ]]; then
    die "this installer only knows Arch and Fedora so far (this is: ${PRETTY_NAME:-unknown}).
Install by hand: wl-clipboard, mkcert, nss tools (certutil) and python3 with venv, then run this script again."
fi
echo "System: ${PRETTY_NAME:-$FAMILY} (using $FAMILY packages)"

# ClipBridge watches the clipboard with 'wl-paste --watch'. GNOME does not support that.
if [[ "${XDG_CURRENT_DESKTOP:-}" == *GNOME* ]]; then
    echo
    echo "Warning: you are on GNOME. GNOME does not offer the clipboard feature the"
    echo "laptop watcher needs, so copies on this laptop will not be noticed."
    echo "(The server and receiving from other devices can still work.)"
    ask "Continue anyway?" || die "stopped."
elif [[ "${XDG_SESSION_TYPE:-}" != "wayland" ]]; then
    echo
    echo "Warning: this is not a Wayland session (XDG_SESSION_TYPE=${XDG_SESSION_TYPE:-unset})."
    echo "ClipBridge's laptop part needs Wayland with wl-clipboard."
    ask "Continue anyway?" || die "stopped."
fi

# ---------------------------------------------------------------- 2. packages
say "Checking packages"
if [[ $FAMILY == arch ]]; then
    PKG_PYTHON="python"
    PKG_NSS="nss"
    PKG_IP="iproute2"
else
    PKG_PYTHON="python3"
    PKG_NSS="nss-tools"
    PKG_IP="iproute"
fi
need=()
command -v wl-paste >/dev/null 2>&1 || need+=("wl-clipboard")
command -v mkcert   >/dev/null 2>&1 || need+=("mkcert")
command -v python3  >/dev/null 2>&1 || need+=("$PKG_PYTHON")
command -v certutil >/dev/null 2>&1 || need+=("$PKG_NSS")
command -v ip       >/dev/null 2>&1 || need+=("$PKG_IP")

if (( ${#need[@]} == 0 )); then
    echo "All needed packages are already installed."
else
    if [[ $FAMILY == arch ]]; then
        cmd=(sudo pacman -S --needed "${need[@]}")
    else
        cmd=(sudo dnf install "${need[@]}")
    fi
    echo "Missing: ${need[*]}"
    echo "I would run:  ${cmd[*]}"
    ask "Run it now? (it will ask for your password)" \
        || die "install the packages yourself, then run this script again."
    "${cmd[@]}"
    for c in wl-paste mkcert python3 certutil ip; do
        command -v "$c" >/dev/null 2>&1 || die "'$c' is still missing after the install."
    done
fi

python3 -c "import venv, ensurepip" 2>/dev/null \
    || die "python3 has no 'venv' support. Install your system's python venv package and run again."

# ---------------------------------------------------------------- 3. Python environments
build_venv() {   # $1 = folder name (server or client)
    local dir="$REPO/$1"
    say "Python environment for $1"
    [[ -x "$dir/.venv/bin/python" ]] || python3 -m venv "$dir/.venv"
    "$dir/.venv/bin/pip" install --quiet --upgrade pip
    "$dir/.venv/bin/pip" install --quiet -r "$dir/requirements.txt" \
        || die "installing the $1 requirements failed (see the message above)."
    echo "$1 environment is ready: $dir/.venv"
}
build_venv server
build_venv client

# ---------------------------------------------------------------- 4. certificate authority
ca_installed() {
    local root
    root="$(mkcert -CAROOT)"
    [[ -f "$root/rootCA.pem" && -f "$root/rootCA-key.pem" ]] || return 1
    compgen -G "/etc/pki/ca-trust/source/anchors/mkcert_development_CA_*" >/dev/null \
        || compgen -G "/etc/ca-certificates/trust-source/anchors/mkcert_development_CA_*" >/dev/null
}

say "Certificate authority"
if ca_installed; then
    echo "The ClipBridge certificate authority is already set up."
else
    echo "ClipBridge uses https, so this laptop needs its own private certificate"
    echo "authority (CA), made by mkcert. I will run:  mkcert -install"
    echo "  - it creates the CA in $(mkcert -CAROOT)"
    echo "  - it adds the CA's PUBLIC certificate to this laptop's trust store"
    echo "    (mkcert asks for your sudo password for that)"
    echo "The CA's PRIVATE key (rootCA-key.pem) stays in that folder. Never copy,"
    echo "share or commit it: whoever has it can make certificates this laptop trusts."
    ask "Run mkcert -install now?" || die "stopped. Run 'mkcert -install' yourself, then run this script again."
    mkcert -install
    ca_installed || echo "Note: could not confirm the trust store entry; continuing."
fi

say "Server certificate"
"$REPO/scripts/make-cert.sh"
[[ -s "$HOME/.config/clipbridge/certs/server.pem" && -s "$HOME/.config/clipbridge/certs/ca.pem" ]] \
    || die "the certificate files were not created."

# ---------------------------------------------------------------- 5. services
say "Services"
command -v systemctl >/dev/null 2>&1 || die "systemd (systemctl) is needed and was not found."
case "$REPO" in
    *[[:space:]%#\&\\]*) die "the folder path contains a space or one of % # & \\ ($REPO). Move ClipBridge to a simpler path and run again." ;;
esac
for unit in clipbridge-server clipbridge-watcher clipbridge-receiver; do
    grep -q '@REPO@' "$REPO/systemd/$unit.service" \
        || die "systemd/$unit.service is an old version without the @REPO@ placeholder. Update the repository files."
done

UNIT_DIR="$HOME/.config/systemd/user"
WL_PASTE="$(command -v wl-paste)"
mkdir -p "$UNIT_DIR"
for unit in clipbridge-server clipbridge-watcher clipbridge-receiver; do
    sed -e "s#@REPO@#$REPO#g" -e "s#@WL_PASTE@#$WL_PASTE#g" \
        "$REPO/systemd/$unit.service" > "$UNIT_DIR/$unit.service"
    echo "Installed $UNIT_DIR/$unit.service"
done

# The services are NOT started at login: you start them when you want them
# ('clipbridge start'). Remember whether the server runs now, to leave it as it was.
server_was_running=""
if systemctl --user is-active --quiet clipbridge-server 2>/dev/null; then
    server_was_running=1
fi

systemctl --user daemon-reload \
    || die "could not reload systemd (is a systemd user session running?)."
systemctl --user restart clipbridge-server
# Already running from an earlier install? Pick up the new unit files.
systemctl --user try-restart clipbridge-watcher clipbridge-receiver || true

echo "Waiting for the server (it checks that this laptop trusts the ClipBridge CA)..."
BASE="${CLIPBRIDGE_URL:-https://localhost:8000}"
URL="$BASE/api/v1/ca"
ok=""
for _ in $(seq 1 20); do
    if "$REPO/client/.venv/bin/python" -c \
        "import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=3)" "$URL" 2>/dev/null; then
        ok=1; break
    fi
    sleep 1
done
if [[ -z "$ok" ]]; then
    echo
    journalctl --user -u clipbridge-server -n 15 --no-pager 2>/dev/null || true
    die "the server did not answer on $URL (see the log above).
If the log looks fine, this laptop may not trust the CA: run 'mkcert -install' and this script again."
fi
echo "The server is running and this laptop trusts its certificate."

# ---------------------------------------------------------------- 6. pair this laptop's own client
say "Pairing this laptop"
already="$("$REPO/client/.venv/bin/python" -c \
    "import sys; sys.path.insert(0, sys.argv[1]); from config import load_config; print('yes' if load_config().get('token') else 'no')" \
    "$REPO/client" 2>/dev/null || echo no)"
if [[ "$already" == "yes" ]]; then
    echo "This laptop's client is already paired (token in ~/.config/clipbridge/client.json)."
else
    echo "Creating a one-time pairing code and registering this laptop's own client..."
    code="$(cd "$REPO/server" && .venv/bin/python -c \
        "from auth import init_auth_tables, create_pairing_code; init_auth_tables(); print(create_pairing_code())")" \
        || die "could not create a pairing code."
    # The code goes through a pipe, not onto a command line.
    if ! printf '%s\n' "$code" | "$REPO/client/.venv/bin/python" "$REPO/client/register.py" "$BASE"; then
        die "pairing this laptop failed (see above). Try later:  clipbridge pair   then   $REPO/client/.venv/bin/python $REPO/client/register.py"
    fi
fi

# ---------------------------------------------------------------- 7. the 'clipbridge' command
say "The clipbridge command"
[[ -x "$REPO/scripts/clipbridge" ]] || chmod +x "$REPO/scripts/clipbridge"
mkdir -p "$HOME/.local/bin"
ln -sf "$REPO/scripts/clipbridge" "$HOME/.local/bin/clipbridge"
echo "Linked $HOME/.local/bin/clipbridge"
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) echo "Note: $HOME/.local/bin is not in your PATH. Add it, or run $REPO/scripts/clipbridge directly." ;;
esac

# Leave the server as it was: if it was not running before, stop it again.
if [[ -z "$server_was_running" ]]; then
    systemctl --user stop clipbridge-server
fi

say "Installation is done"
echo "Packages, Python environments, certificates, services, this laptop's pairing and the 'clipbridge' command are ready."
if [[ -z "$server_was_running" ]]; then
    echo "ClipBridge is installed but not running, and it will not start at login."
fi
echo "Start it with:  clipbridge start     Stop it with:  clipbridge stop"
echo
echo "To add a phone or tablet: install the ClipBridge app, run  clipbridge start  and then  clipbridge pair."
echo "The app shows a fingerprint; compare it with the one clipbridge pair prints before you tap Trust."
