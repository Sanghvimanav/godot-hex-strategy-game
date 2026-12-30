"""Select validation from committed Git objects. No worktree content is executed."""
import argparse
from pathlib import Path
import posixpath
import re
import subprocess
from urllib.parse import unquote, urlsplit

from factory_runner import SYSTEM_ENV, linked_common


# Public guides only. Research policy and new paths require a separate review.
GUIDES = {
    "docs/ai/arena-dashboard.md",
    "docs/ai/checks.md",
    "docs/ai/mistake-review.md",
    "docs/ai/offline-match.md",
    "docs/ai/sentinel-demo.md",
    "docs/ai/tactical-puzzles.md",
    "docs/ai/training-export.md",
}


def git(*args):
    return subprocess.check_output(["/usr/bin/git", *args], env=SYSTEM_ENV)


def guides(base, head):
    if not all(re.fullmatch("[0-9a-f]{40}", ref) for ref in (base, head)):
        return []
    try:
        raw = git("diff", "--raw", "-z", "--no-renames", "--ignore-submodules=none",
                  base, head, "--").decode().split("\0")
    except (subprocess.CalledProcessError, UnicodeDecodeError):
        return []
    paths = []
    for meta, path in zip(raw[::2], raw[1::2]):
        old, new, _, _, status = meta.split()
        if (old, new, status) not in {(":000000", "100644", "A"), (":100644", "100644", "M")}:
            return []
        if path not in GUIDES:
            return []
        paths.append(path)
    return paths


def validate(base, head):
    paths = guides(base, head)
    if not paths:
        return "full"
    git("diff", "--check", base, head, "--")
    tracked = set(git("ls-tree", "-r", "-t", "-z", "--name-only", head).split(b"\0"))
    for path in paths:
        text = git("cat-file", "blob", f"{head}:{path}").decode()
        if not text.strip() or "\0" in text:
            raise ValueError(f"{path} must be nonempty UTF-8 Markdown")
        for link in re.findall(r"\]\(<?([^\s)>]+)", text):
            url = urlsplit(link)
            if url.scheme or url.netloc or not url.path:
                continue
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(url.path)))
            if resolved.lstrip("/").encode() not in tracked:
                raise ValueError(f"{path} contains a missing relative link target")
    return "docs"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    parser.add_argument("head")
    parser.add_argument("--worktree", type=Path)
    args = parser.parse_args()
    if args.worktree:
        linked_common(args.worktree.resolve(strict=True))
        actual = git("-C", str(args.worktree), "rev-parse", "HEAD").decode().strip()
        if actual != args.head or git("-C", str(args.worktree), "status", "--porcelain"):
            parser.error("Expected clean worktree at the tested revision")
    print(validate(args.base, args.head))
