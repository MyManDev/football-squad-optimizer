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
draw exactly as they do from the package file. Each also keeps its copyright line and the
address of the SIL Open Font License. Under that license a cut is a Modified Version, which may
not carry a Reserved Font Name. Of the five families only IBM Plex Mono reserves one, "Plex":
IBM's license says so, although the package's LICENSE, made from the fonts' copyright lines,
leaves that line out. Its two cuts are therefore named SquadOpt Mono inside the file, and
fonts.css still calls the face IBM Plex Mono. Barlow Semi Condensed, Bebas Neue, Space Grotesk
and Allura reserve no name, so their cuts keep theirs.

sources.json, written beside the cuts, records the package, version and sha256 of the file
each cut was taken from. fonts.test.ts compares those digests with the installed packages, so
an upgrade that changes one of the files fails there until this script has been run again.

Run from the repository root after `npm ci` in web/, when a package is upgraded or the
signature changes:

    python -m scripts.subset_web_fonts

It needs fontTools and brotli (pip install fonttools brotli), which the project's dependencies
leave out. fonts.test.ts checks the files' letters against fonts.css and the signature.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "web" / "node_modules" / "@fontsource"
OUT = ROOT / "web" / "src" / "design" / "fonts"
SOURCES = OUT / "sources.json"

#: Ğ ğ İ Ş ş: the Turkish letters outside the latin subset's range.
TURKISH = [0x011E, 0x011F, 0x0130, 0x015E, 0x015F]

#: The faces fonts.css declares, as (package, weight).
FACES = [
    ("barlow-semi-condensed", 800),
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

#: The packages whose license reserves a font name: the reserved name, and the replacements
#: that take it out of a cut's names.
RESERVED = {
    "ibm-plex-mono": ("Plex", {"IBM Plex Mono": "SquadOpt Mono", "IBMPlexMono": "SquadOptMono"}),
}

#: The name records that name the font: family, unique identifier, full name, PostScript name,
#: and the typographic family and subfamily.
FONT_NAME_IDS = (1, 3, 4, 6, 16, 17)


def rename(font: TTFont, reserved: str, replacements: dict[str, str]) -> None:
    """Take `reserved` out of every record of `font` that names the font."""
    for record in font["name"].names:
        if record.nameID not in FONT_NAME_IDS:
            continue
        text = record.toUnicode()
        for old, new in replacements.items():
            text = text.replace(old, new)
        if reserved in text:
            raise SystemExit(f"name record {record.nameID} still holds {reserved!r}: {text!r}")
        record.string = text


def cut(package: str, source: Path, target: Path, *, unicodes: list[int]) -> dict[str, str]:
    """Write `source` holding only `unicodes` (and what its features reach) to `target`.

    Returns what sources.json records for the cut: the package, its version, and the path and
    sha256 of `source`.
    """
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
    if package in RESERVED:
        rename(font, *RESERVED[package])
    font.flavor = "woff2"
    font.save(target, reorderTables=False)
    print(f"{target.relative_to(ROOT)}: {target.stat().st_size} bytes")
    manifest = json.loads((PACKAGES / package / "package.json").read_text(encoding="utf-8"))
    return {
        "package": f"@fontsource/{package}",
        "version": manifest["version"],
        "source": source.relative_to(PACKAGES / package).as_posix(),
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    sources: dict[str, dict[str, str]] = {}
    for package, weight in FACES:
        target = OUT / f"{package}-turkish-{weight}-normal.woff2"
        sources[target.name] = cut(
            package,
            PACKAGES / package / "files" / f"{package}-latin-ext-{weight}-normal.woff2",
            target,
            unicodes=TURKISH,
        )
    target = OUT / "allura-signature-400-normal.woff2"
    sources[target.name] = cut(
        "allura",
        PACKAGES / "allura" / "files" / "allura-latin-400-normal.woff2",
        target,
        unicodes=sorted({ord(letter) for letter in SIGNATURE}),
    )
    SOURCES.write_text(json.dumps(sources, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{SOURCES.relative_to(ROOT)}: {len(sources)} sources")


if __name__ == "__main__":
    main()
