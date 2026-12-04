"""Set the private preview password from stdin. Run as root on the server."""

import os
import grp
import subprocess
import sys
import tempfile
from pathlib import Path

password_file = Path("/etc/nginx/voiceide.htpasswd")
code = sys.stdin.readline().rstrip("\r\n")
if not code:
    raise SystemExit("Pass the access password on stdin")

hashed = subprocess.run(["openssl", "passwd", "-apr1", "-stdin"], input=code + "\n",
                        text=True, capture_output=True, check=True).stdout.strip()
with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=password_file.parent,
                                 prefix="voiceide.htpasswd.", delete=False) as stream:
    temporary = Path(stream.name)
    stream.write(f"lipengwan267:{hashed}\n")
try:
    os.chown(temporary, 0, grp.getgrnam("www-data").gr_gid)
    temporary.chmod(0o640)
    os.replace(temporary, password_file)
finally:
    temporary.unlink(missing_ok=True)
Path("/var/lib/voiceide/access-code").unlink(missing_ok=True)
print("Updated Nginx access credentials")
