#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Verify complete release/feed checksums before smoke, image building or copying."""
import argparse
from pathlib import Path
from release import verify_release
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('release',type=Path)
args = parser.parse_args()
verify_release(args.release.resolve())
print('PASS: complete release and feed checksums')
