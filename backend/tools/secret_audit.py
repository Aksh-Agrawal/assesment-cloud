"""Scan tracked and nonignored source plus browser bundles without printing credentials."""

import re
import subprocess
from pathlib import Path


def main():
    files = subprocess.check_output([
        "git", "-c", f"safe.directory={Path.cwd().as_posix()}", "ls-files", "-z",
        "--cached", "--others", "--exclude-standard",
    ]).decode().split("\0")
    secrets = []
    for name in (".env.local", "backend/.env", "web/.env.local"):
        path = Path(name)
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and any(word in key for word in ("SECRET", "PASSWORD", "DATABASE_URL", "KEY")):
                value = value.strip().strip("\"'")
                if len(value) >= 16:
                    secrets.append(value.encode())
    paths = [Path(name) for name in files if name]
    paths += list(Path("web/.next/static").rglob("*.js"))
    patterns = [
        rb"sb_secret_[A-Za-z0-9_-]{20,}",
        rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
        rb"postgres(?:ql)?(?:\+psycopg)?://[^\s:]+:[^\s@]{12,}@",
    ]
    failures = []
    for path in paths:
        if not path.is_file():
            continue
        data = path.read_bytes()
        if any(value in data for value in secrets) or any(re.search(p, data) for p in patterns):
            failures.append(str(path))
    if failures:
        raise SystemExit("FAIL: inspect possible credentials in " + ", ".join(failures))
    print(f"PASS: {len(paths)} source/bundle files; no known local secrets or credential patterns")


if __name__ == "__main__":
    main()
