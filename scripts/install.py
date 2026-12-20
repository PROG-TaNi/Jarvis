"""Put Jarvis in the Start menu, and if you like, start it whenever you sign in to Windows.

    .venv\\Scripts\\python scripts\\install.py             a "Jarvis" entry in the Start menu: it opens the app,
                                                         and the app wakes Jarvis if it isn't running
    .venv\\Scripts\\python scripts\\install.py --startup   also start Jarvis quietly when you sign in (the same as
                                                         Settings > General > "Start Jarvis when I sign in to Windows")
    .venv\\Scripts\\python scripts\\install.py --remove    take both away again

Nothing else on the laptop is changed: no registry, no services, no Task Scheduler.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.coinit_flags = 0

from ui.launch import add_to_start_menu, menu_shortcut, start_with_windows, starts_with_windows  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Start-menu entry and start-up for Jarvis")
    ap.add_argument("--startup", action="store_true", help="also start Jarvis when you sign in")
    ap.add_argument("--remove", action="store_true", help="remove the Start-menu entry and the start-up")
    args = ap.parse_args()
    if args.remove:
        menu_shortcut().unlink(missing_ok=True)
        start_with_windows(False)
        print("Removed Jarvis from the Start menu and from start-up.")
        return 0
    print(f"Start menu: {add_to_start_menu()}")
    if args.startup:
        start_with_windows(True)
    print("Starts when you sign in:", "yes" if starts_with_windows() else
          "no (to switch it on: the app's Settings > General, or run this again with --startup)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
