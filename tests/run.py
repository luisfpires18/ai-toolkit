"""Run the toolkit tests inside Blender in background mode, from the repository root:

    bash scripts/blender.sh toolkit/blender/tests/run.py [-k <name pattern>]

Exits 1 when a test fails or none ran.
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))  # the folder that holds toolkit/

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
program = unittest.main(module=None, argv=["run.py", "discover", "-s", str(HERE), "-t", str(HERE), *args],
                        exit=False, verbosity=2)
sys.exit(0 if program.result.wasSuccessful() and program.result.testsRun else 1)
