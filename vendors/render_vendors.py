#!/usr/bin/env python3
"""Render the BranchLink intent for Cisco Catalyst SD-WAN. --check fails if the file on disk is stale."""
import pathlib, sys
import jinja2, yaml
HERE = pathlib.Path(__file__).resolve().parent


def cisco():
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(HERE), trim_blocks=True, undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
    env.filters["dscp"] = lambda tos: int(tos, 16) >> 2
    return env.get_template("cisco-policy.j2").render(**yaml.safe_load((HERE.parent / "sot.yml").read_text()), color={"inet": "biz-internet", "mpls": "mpls"})


if __name__ == "__main__":
    f = HERE / "cisco-policy.txt"
    if "--check" in sys.argv:
        sys.exit(f.read_text() != cisco())
    f.write_text(cisco()); print("rendered", f.name)
