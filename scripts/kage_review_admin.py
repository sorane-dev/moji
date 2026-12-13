#!/usr/bin/env python3
"""Bootstrap or recover the KAGE review administrator. The code is never printed."""
import argparse
import hashlib
import os
from pathlib import Path
import secrets
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remote", action="store_true", help="Use the production reviews D1")
    parser.add_argument("--persist-to", type=Path, help="Local Wrangler data directory")
    parser.add_argument("--output", required=True, type=Path, help="New private file outside the repo")
    args = parser.parse_args()
    path = args.output.resolve()
    if path.is_relative_to(ROOT) or (args.remote and args.persist_to):
        parser.error("Use a private path outside the checkout. --persist-to is local only.")
    code = secrets.token_hex(32)
    digest = hashlib.sha256(code.encode()).hexdigest()
    sql = f"""
    INSERT INTO members(id,team,name,admin) VALUES('owner','moji','masanork',1)
      ON CONFLICT(id) DO NOTHING;
    DELETE FROM credentials WHERE member='owner' AND kind='invite';
    INSERT INTO credentials(digest,member,kind,expires)
      VALUES('{digest}','owner','invite',unixepoch()+86400);
    """
    command = ["wrangler", "d1", "execute", "KAGE_REVIEWS", "--config", "site/wrangler.jsonc",
               "--remote" if args.remote else "--local", "--command", sql]
    if args.persist_to:
        command.extend(["--persist-to", str(args.persist_to.resolve())])
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        out.write(code + "\n")
    subprocess.run(command, cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
