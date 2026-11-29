"""A fingerprint of a cache directory (paths and sizes), to skip saving an unchanged cache."""
import hashlib
import os
import sys

h = hashlib.sha256()
for d, _, files in sorted(os.walk(sys.argv[1])):
    for f in sorted(files):
        p = os.path.join(d, f)
        try:
            h.update(f"{os.path.relpath(p, sys.argv[1])} {os.path.getsize(p)}\n".encode())
        except OSError:
            pass
print(h.hexdigest())
