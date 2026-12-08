"""Dashboard CSS takes colour, spacing, radius and type from theme.css tokens only."""

import re
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "dashboard" / "src"
DECLARATION = re.compile(r"[{;]\s*([a-z-]+)\s*:\s*([^;{}]+)")
SPACING = re.compile(
    r"^(padding|margin|scroll-padding|scroll-margin)(-[a-z-]+)?$|^(row-|column-)?gap$"
)
PX = re.compile(r"(?<![\w.-])\d*\.?\d+px\b")
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(rgb|rgba|hsl|hsla|oklch)\(\s*\d")


class DesignTokens(unittest.TestCase):
    maxDiff = None

    def test_css_uses_tokens(self):
        found = []
        for path in sorted(SRC.rglob("*.css")):
            if path.name == "theme.css":
                continue
            text = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
            for prop, value in DECLARATION.findall(text):
                bad = (
                    (SPACING.match(prop) or prop.endswith("radius") or prop == "font-size")
                    and PX.search(value)
                ) or COLOUR.search(value)
                if bad:
                    found.append(f"{path.relative_to(SRC).as_posix()}: {prop}: {value.strip()}")
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
