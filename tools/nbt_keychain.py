#!/usr/bin/env python3
"""macOS OpenSSH askpass helper for a previously trusted HU."""
import ipaddress
import os
from pathlib import Path
import subprocess
import sys


def lookup(address):
    account = f"root@{ipaddress.IPv4Address(address)}"
    return ["/usr/bin/security", "find-generic-password", "-s", "nbt-evo.ssh", "-a", account]


def ssh_command(address, user="root", port=22):
    if sys.platform != "darwin" or user != "root" or port != 22:
        return ["ssh"]
    found = subprocess.run(lookup(address), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if found.returncode:
        return ["ssh"]
    return [
        "/usr/bin/env", f"SSH_ASKPASS={Path(__file__).resolve()}",
        "SSH_ASKPASS_REQUIRE=force", f"NBT_SSH_ADDRESS={address}",
        "/usr/bin/ssh", "-o", "StrictHostKeyChecking=yes",
        "-o", "NumberOfPasswordPrompts=1", "-o", "KbdInteractiveAuthentication=no",
    ]


if __name__ == "__main__":
    address = os.environ.get("NBT_SSH_ADDRESS")
    if not address or len(sys.argv) != 2 or sys.argv[1].strip() != f"root@{address}'s password:":
        sys.exit(1)
    command = lookup(address)
    os.execv(command[0], command + ["-w"])
