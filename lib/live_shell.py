"""Open a shell into this job for the owner: an SSH server on localhost, and a tunnel to the owner's server.

  live_shell.py DIR SHARD        DIR holds bundle.json, decrypted by the workflow

The client makes the keys for this one run and keeps the login key; the tunnel key can only listen on this shard's port over
there. Nothing listens on a public address, and nothing but one line is printed. Any failure leaves the job as it was.
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

PORT = 2222
ENTER = """# The recipe's own environment and folder, once it has started; then the command, or a shell.
cd "$HOME/.live"
if [ -f env ]; then . ./env; fi
export SRC="${SRC:-%(src)s}"
cd "$SRC" 2>/dev/null || cd "$HOME"
if [ $# -gt 0 ]; then exec "$@"; fi
exec bash -i
"""


def main():
    d, shard = Path(sys.argv[1]).resolve(), sys.argv[2]
    b = json.loads((d / "bundle.json").read_text())
    (d / "bundle.json").unlink()
    if shard not in b["ports"]:
        sys.exit("live shell: no port for this shard")

    def put(name, text):
        (d / name).write_text(text)
        (d / name).chmod(0o600)
        return str(d / name)

    host = put("host", b["host_key"])
    keys = put("authorized_keys", b["login_pub"])
    tunnel = put("tunnel", b["tunnel_key"])
    known = put("known_hosts", f"{b['server']} {b['server_key']}\n")
    put("enter", ENTER % {"src": os.path.join(os.environ["GITHUB_WORKSPACE"], "src")})
    home = Path.home() / ".live"
    if not home.exists():
        home.symlink_to(d)
    if not os.path.exists("/usr/sbin/sshd") and shutil.which("apt-get"):
        subprocess.run("sudo apt-get update -q && sudo apt-get install -y -q --no-install-recommends openssh-server",
                       shell=True, check=True, stdout=subprocess.DEVNULL)
    config = put("sshd_config", f"""ListenAddress 127.0.0.1:{PORT}
HostKey {host}
AuthorizedKeysFile {keys}
StrictModes no
PasswordAuthentication no
KbdInteractiveAuthentication no
UsePAM yes
PidFile none
AllowUsers {os.environ.get('USER') or 'runner'}
AllowTcpForwarding local
Subsystem sftp internal-sftp
""")
    subprocess.run(["sudo", "mkdir", "-p", "/run/sshd"] if sys.platform == "linux" else ["true"], check=True)
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    subprocess.run(["sudo", "/usr/sbin/sshd", "-t", "-f", config], check=True)
    subprocess.Popen(["sudo", "/usr/sbin/sshd", "-D", "-f", config], start_new_session=True, **quiet)
    out = shlex.join(["ssh", "-N", "-T", "-i", tunnel, "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
                      "-o", f"UserKnownHostsFile={known}", "-o", "StrictHostKeyChecking=yes", "-o", "ExitOnForwardFailure=yes",
                      "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=20",
                      "-R", f"127.0.0.1:{b['ports'][shard]}:127.0.0.1:{PORT}", f"{b['user']}@{b['server']}"])
    subprocess.Popen(["bash", "-c", f"for i in $(seq 200); do {out}; sleep 5; done"], start_new_session=True, **quiet)
    print("live shell: started")


if __name__ == "__main__":
    main()
