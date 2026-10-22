#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Check source SPDX headers, using REUSE sidecars for comment-free formats."""
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
paths = subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=root).decode().split('\0')
missing = []
for name in paths:
    if not name or name == 'LICENSE':
        continue
    path = root/name
    sidecar = Path(str(path)+'.license')
    text = path.read_text() if path.is_file() else ''
    if 'SPDX-License-Identifier: BSD-3-Clause' not in '\n'.join(text.splitlines()[:5]):
        if not sidecar.is_file() or 'SPDX-License-Identifier: BSD-3-Clause' not in sidecar.read_text():
            missing.append(name)
if missing:
    print('Missing SPDX header or sidecar:\n'+'\n'.join(missing),file=sys.stderr)
    sys.exit(1)
print('PASS: all source files have SPDX headers or license sidecars')
