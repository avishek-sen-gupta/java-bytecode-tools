"""Pytest configuration for ast-emit tests."""

import sys
from pathlib import Path

# Add parent directory to path so pytest can import the modules
sys.path.insert(0, str(Path(__file__).parent.parent))
