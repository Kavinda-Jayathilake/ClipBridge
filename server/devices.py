import sys
from datetime import datetime

from auth import delete_device, init_auth_tables, list_devices


def local(ts):
    """Convert a stored UTC timestamp to the laptop's local time for display."""
    if not ts:
        return "-"
    return datetime.fromisoformat(ts).astimezone().strftime("%Y-%m-%d %H:%M:%S")


init_auth_tables()
args = sys.argv[1:]

if not args or args[0] == "list":
    rows = list_devices()
    if not rows:
        print("No paired devices.")
    else:
        print(f"{'ID':<10} {'NAME':<20} {'PAIRED':<21} LAST SEEN")
        for d in rows:
            print(
                f"{d['device_id'][:8]:<10} {d['device_name']:<20} "
                f"{local(d['created_at']):<21} {local(d['last_seen'])}"
            )
elif args[0] == "remove" and len(args) == 2 and len(args[1]) >= 4:
    matches = [d for d in list_devices() if d["device_id"].startswith(args[1])]
    if len(matches) != 1:
        sys.exit(f"Need exactly one match for '{args[1]}', found {len(matches)}. "
                 "Use more characters of the ID.")
    delete_device(matches[0]["device_id"])
    print(f"Removed {matches[0]['device_name']} ({matches[0]['device_id'][:8]}).")
else:
    sys.exit("Usage: devices.py [list | remove <id-prefix, at least 4 characters>]")
