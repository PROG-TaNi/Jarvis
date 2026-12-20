"""Jarvis's window. Double-click to open it, or: .venv\\Scripts\\pythonw app.pyw

Jarvis itself keeps listening for "Hey Jarvis" whether this window is open or not.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.coinit_flags = 0   # as in Jarvis itself

from ui.app.main import main  # noqa: E402

sys.exit(main())
