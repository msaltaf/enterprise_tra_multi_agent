"""
Shared utilities for tests and scripts
"""
import sys
from pathlib import Path

def setup_project_path():
    """Add project root to Python path for imports"""
    project_root = Path(__file__).parent.parent.parent
    sys.path.insert(0, str(project_root))
    return project_root