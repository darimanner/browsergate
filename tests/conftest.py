import os
import sys
from pathlib import Path

# agent.py reads ENGINE at import and imports engines.<ENGINE> from node/.
os.environ.setdefault("ENGINE", "chrome")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "node"))
