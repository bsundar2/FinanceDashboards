"""Packages skills/budget-setup as dist/budget-setup.zip, to share with
people who don't have this repo.

The skill carries its own copy of src/budget_template.py (the builder has no
dependency beyond openpyxl), so it runs without the rest of the project. The
copy is made here, never edited by hand; tests/test_skill_package.py fails
if it drifts.

    python skills/package_skill.py
"""

import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "budget-setup"
BUILDER_SOURCE = ROOT / "src" / "budget_template.py"
BUILDER_COPY = SKILL / "scripts" / "build_template.py"


def sync_builder() -> None:
    BUILDER_COPY.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(BUILDER_SOURCE, BUILDER_COPY)


def package(out_dir: Path = ROOT / "dist") -> Path:
    sync_builder()
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "budget-setup.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(SKILL.rglob("*")):
            if path.is_file() and not {"__pycache__", "evals"} & set(path.parts):
                archive.write(path, Path("budget-setup") / path.relative_to(SKILL))
    return target


if __name__ == "__main__":
    print(f"Wrote {package()}")
    sys.exit(0)
