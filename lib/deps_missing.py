"""Print the package folders of a checkout (the root and every tools/*/ with its own lockfile) whose
packages are not completely installed. npm writes node_modules/.package-lock.json when an install ends."""
import json
import sys
from pathlib import Path


def has_packages(lockfile):
    try:
        packages = json.loads(lockfile.read_text()).get("packages")
    except (OSError, ValueError):
        return True
    return packages is None or any("node_modules/" in name for name in packages)


def missing(root):
    root = Path(root)
    folders = [root, *sorted(p for p in root.glob("tools/*") if p.is_dir())]
    return [folder.relative_to(root).as_posix() for folder in folders
            if (folder / "package-lock.json").is_file()
            and has_packages(folder / "package-lock.json")
            and not (folder / "node_modules" / ".package-lock.json").is_file()]


if __name__ == "__main__":
    for name in missing(sys.argv[1] if len(sys.argv) > 1 else "."):
        print(name)
