"""Reject symbolic links in a downloaded deployment tree."""

import os
import sys
from pathlib import Path

root = Path(sys.argv[1])
if root.is_symlink() or not root.is_dir():
    raise ValueError("deployment no es un directorio seguro")
for directory, subdirs, files in os.walk(root):
    if any((Path(directory) / name).is_symlink() for name in subdirs + files):
        raise ValueError("deployment contiene un enlace simbólico")
