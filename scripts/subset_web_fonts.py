"""Cut the web app's small font files out of the @fontsource packages.

The site serves two kinds of font file it does not take whole from a package
(web/src/design/fonts/):

* the Turkish letters of each face fonts.css declares: Ğ ğ İ Ş ş, cut from the package's
  latin-ext file. Every other Turkish letter (ç ö ü, the dotless i, â î û) is in the latin
  file. A Turkish page used to download the whole latin-ext file (9 to 14 kB a weight) for
  these five letters; the cut is 1.5 to 3.5 kB, and the latin-ext file now loads only for the
  letters it alone holds (Č, ł, ő and the like in a player's name).
* Allura, the opening's script face, holding only the letters of the maker's signature
  (OpeningMark.tsx): 4.6 kB in place of the package's 26.5 kB latin file.

Each cut keeps the glyphs' outlines, metrics, hinting and every OpenType feature (kerning,
ligatures, the final forms of the script face, the Turkish locl substitutions), so the letters
draw exactly as they do from the package file. The font names and the SIL Open Font License
text in each font are kept; none of the four families reserves a font name.

Run from the repository root after `npm ci` in web/, when a package is upgraded or the
signature changes:

    python scripts/subset_web_fonts.py

It needs fontTools and brotli (pip install fonttools brotli). fonts.test.ts checks the
files' letters against fonts.css and the signature.
"""

from __future__ import annotations

from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "web" / "node_modules" / "@fontsource"
OUT = ROOT / "web" / "src" / "design" / "fonts"

#: Ğ ğ İ Ş ş: the Turkish letters outside the latin subset's range.
TURKISH = [0x011E, 0x011F, 0x0130, 0x015E, 0x015F]

#: The faces fonts.css declares, as (package, weight).
FACES = [
    ("bebas-neue", 400),
    ("space-grotesk", 400),
    ("space-grotesk", 500),
    ("space-grotesk", 600),
    ("space-grotesk", 700),
    ("ibm-plex-mono", 500),
    ("ibm-plex-mono", 600),
]

#: The opening's signature, as OpeningMark.tsx sets it.
SIGNATURE = "MyManDev Still Building"


def cut(source: Path, target: Path, *, unicodes: list[int]) -> None:
    """Write `source` holding only `unicodes` (and what its features reach) to `target`."""
    options = subset.Options()
    options.layout_features = ["*"]
    options.layout_scripts = ["*"]
    options.name_IDs = ["*"]
    options.name_languages = ["*"]
    options.name_legacy = True
    options.notdef_outline = True
    options.flavor = "woff2"
    font = TTFont(source, recalcTimestamp=False)
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=unicodes)
    subsetter.subset(font)
    font.flavor = "woff2"
    font.save(target, reorderTables=False)
    print(f"{target.relative_to(ROOT)}: {target.stat().st_size} bytes")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for package, weight in FACES:
        cut(
            PACKAGES / package / "files" / f"{package}-latin-ext-{weight}-normal.woff2",
            OUT / f"{package}-turkish-{weight}-normal.woff2",
            unicodes=TURKISH,
        )
    cut(
        PACKAGES / "allura" / "files" / "allura-latin-400-normal.woff2",
        OUT / "allura-signature-400-normal.woff2",
        unicodes=sorted({ord(letter) for letter in SIGNATURE}),
    )


if __name__ == "__main__":
    main()
