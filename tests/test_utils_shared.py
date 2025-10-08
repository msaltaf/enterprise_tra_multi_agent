import sys
import logging

def setup_test_environment():
    """Set up backend path and logging for tests."""
    if 'backend' not in sys.path:
        sys.path.append('backend')
    logging.basicConfig(level=logging.WARNING)
