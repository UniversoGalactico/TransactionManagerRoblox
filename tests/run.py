"""Run the portable tests with system Lua 5.4."""
from pathlib import Path
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1]
suite=sys.argv[1] if len(sys.argv)>1 else "tests/studio_mock.lua"
raise SystemExit(subprocess.run(["lua5.4",suite],cwd=ROOT).returncode)
