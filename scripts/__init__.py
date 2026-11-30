import sys
from pathlib import Path

_PROJECTS_ROOT = Path("/home/jeremy")
if str(_PROJECTS_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECTS_ROOT))
from oth_shared import Config
