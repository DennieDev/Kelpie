# SPDX-License-Identifier: AGPL-3.0-or-later
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent
IMAGE_TAG = re.compile(r"ghcr\.io/denniedev/kelpie:(\d[\w.-]*)")


def test_docs_use_the_current_image_tag() -> None:
    """The docs name the image of the release they are published with."""
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    expected = re.sub(r"rc(\d+)$", r"-rc.\1", version)
    pages = [*ROOT.glob("site/src/content/docs/**/*.md*"), ROOT / "README.md"]
    stale = {
        f"{page.relative_to(ROOT)}: {tag}"
        for page in pages
        for tag in IMAGE_TAG.findall(page.read_text())
        if tag != expected
    }
    assert not stale, f"expected {expected}, found:\n" + "\n".join(sorted(stale))
