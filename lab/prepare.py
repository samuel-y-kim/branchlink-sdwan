#!/usr/bin/env python3
"""Turn a rendered config into a FortiGate day-0 file: fill in secrets and add lab-only access.
    prepare.py <build/site.conf> <secrets file> <ssh public key file>  > user_data
Secrets are KEY=value lines created on the host by lab/host.sh. They never leave it."""
import re, sys


def prepare(conf, secrets, pubkey):
    def fill(m):
        if m.group(1) not in secrets:
            raise SystemExit(f"no secret for {m.group(1)}")
        return secrets[m.group(1)]
    conf = "".join(l for l in conf.splitlines(True) if not l.startswith("#"))
    out = re.sub(r"__([A-Z0-9_]+?)__", fill, conf)
    # Lab-only: SSH from the host over the isolated internet segment. No trusted hosts on purpose:
    # FortiOS also applies them to ping, which would break the SD-WAN probes.
    return out + f'''config system interface
    edit "port1"
        append allowaccess ssh
    next
end
config system admin
    edit "admin"
        set password "{secrets['ADMIN_PW']}"
        set ssh-public-key1 "{pubkey.strip()}"
    next
end
'''


if __name__ == "__main__":
    conf, sec, key = (open(a).read() for a in sys.argv[1:4])
    sys.stdout.write(prepare(conf, dict(l.split("=", 1) for l in sec.split() if "=" in l), key))
