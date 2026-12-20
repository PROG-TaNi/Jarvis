"""Jarvis's desktop pet, the golden orb. Switch it on in the app (Settings > Desktop pet) or say "show the pet".

To start it by hand: .venv\\Scripts\\pythonw pet.pyw
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.coinit_flags = 0   # as in Jarvis itself

from ui.app.pet import main  # noqa: E402

sys.exit(main())
