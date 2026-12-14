import os
import tempfile

# Isolated data directory for the whole test session (set before elg.config is imported).
os.environ["ELG_DATA"] = tempfile.mkdtemp(prefix="elg-test-")
os.environ.setdefault("ELG_MAX_WORKERS", "2")
