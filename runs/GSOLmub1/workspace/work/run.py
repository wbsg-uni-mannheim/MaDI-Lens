"""Isolated launcher for trusted workspace scripts and local dependencies."""
import sys,runpy
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'work/pylibs'))
sys.path.insert(0,str(root/'work'))
script=sys.argv.pop(1)
runpy.run_path(str(root/script),run_name='__main__')
