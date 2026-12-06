"""Entry script for FreeCADCmd: `FreeCADCmd <staged>/fcbuild_worker/worker_entry.py`.

Do not rename this to main.py: FreeCAD 26.3 silently does not run a script with that name.

The orchestrator copies this package to a temp directory as `fcbuild_worker` and points
FCBUILD_WORKER_ROOT at that directory's parent. The real work is in driver.py; this file only
makes the package importable (FreeCADCmd's sys.path is not ours to rely on).
"""

import os
import sys

sys.path.insert(0, os.environ["FCBUILD_WORKER_ROOT"])

from fcbuild_worker.driver import main  # type: ignore[import-not-found]

main()
