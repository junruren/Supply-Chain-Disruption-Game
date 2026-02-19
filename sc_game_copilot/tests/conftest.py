from __future__ import annotations

import sys
from pathlib import Path


# Allow `import sc_game_copilot...` when running `pytest` from inside
# the `sc_game_copilot/` directory.
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
