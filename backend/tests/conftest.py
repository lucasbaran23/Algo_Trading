import os
import sys
from pathlib import Path

os.environ.setdefault("MARKETS", "all")       # the test suite covers every market; focus mode has its own test

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
