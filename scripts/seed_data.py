"""Entry point for loading the demo dataset."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.seed import seed  # noqa: E402

if __name__ == "__main__":
    asyncio.run(seed())
