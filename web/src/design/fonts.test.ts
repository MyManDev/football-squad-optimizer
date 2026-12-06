/**
 * The site serves its own type: fonts.css declares the faces, the build copies the files into
 * assets/, and no reader's browser asks a font host for anything. Each face the stylesheets ask
 * for comes in three files, and this holds fonts.css to them. latin names the package's file with
 * the range the package publishes; latin-ext names the package's file with that range less
 * Ğ ğ İ Ş ş; the Turkish cut under src/design/fonts/ holds exactly those five letters, read from
 * its own character map. The opening's Allura cut holds every letter the signature shows.
 *
 * sources.json ties each cut to the package file it was cut from by that file's sha256, so a
 * package upgrade that changes the file fails here until the cuts are rebuilt. No cut carries a
 * reserved font name, and each keeps its copyright line and license address. index.html
 * preloads exactly the faces the first screen sets, and neither it nor the entry brings a font
 * host back beside the local files.
 */
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { brotliDecompressSync } from "node:zlib";

import { describe, expect, it } from "vitest";

const WEB = join(__dirname, "../..");
const FONTS = join(WEB, "src/design/fonts");
const read = (relative: string) => readFileSync(join(WEB, relative), "utf-8");

/** The faces the stylesheets ask for; each comes as latin-ext, the Turkish cut, then latin. */
const FACES = [
  ["Barlow Semi Condensed", 800],
  ["Bebas Neue", 400],
  ["Space Grotesk", 400],
  ["Space Grotesk", 500],
  ["Space Grotesk", 600],
  ["Space Grotesk", 700],
  ["IBM Plex Mono", 500],
  ["IBM Plex Mono", 600],
] as const;
const SUBSETS = ["latin-ext", "turkish", "latin"] as const;

/** Ğ ğ İ Ş ş: the Turkish letters outside latin, which the Turkish cut holds. */
const TURKISH = [0x011e, 0x011f, 0x0130, 0x015e, 0x015f];
const TURKISH_RANGE = "U+011E-011F, U+0130, U+015E-015F";

/** The faces index.html preloads: those the first screen sets before the stylesheet is read. */
const PRELOADED = ["Bebas Neue 400 latin", "Space Grotesk 400 latin", "Space Grotesk 400 turkish"];

/** The font names a family's license reserves, by package: IBM's license reserves "Plex". */
const RESERVED_NAMES: Record<string, string> = { "@fontsource/ibm-plex-mono": "Plex" };

type Face = Record<"family" | "style" | "weight" | "display" | "src" | "range", string>;

function declaredFaces(css: string): Face[] {
  const bodies = [...css.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/@font-face\s*\{([^}]*)\}/g)];
  return bodies.map(([, body]) => {
    const value = (name: string) =>
      (body!.match(new RegExp(`${name}:\\s*([^;]+);`))?.[1] ?? "").replace(/\s+/g, " ").trim();
    return {
      family: value("font-family").replace(/"/g, ""),
      style: value("font-style"),
      weight: value("font-weight"),
      display: value("font-display"),
      src: value("src"),
      range: value("unicode-range"),
    };
  });
}

/** The code points a CSS unicode-range names. */
function rangePoints(range: string): Set<number> {
  const points = new Set<number>();
  for (const part of range.split(",")) {
    const [first, last = first] = part.trim().replace(/^U\+/, "").split("-");
    for (let point = parseInt(first!, 16); point <= parseInt(last!, 16); point++) points.add(point);
  }
  return points;
}

const sorted = (points: Iterable<number>) => [...points].sort((a, b) => a - b);

/** The UIntBase128 at `at` in a WOFF2 table directory, and the offset after it. */
function base128(data: Buffer, at: number): [number, number] {
  let value = 0;
  for (let read = 0; read < 5; read++) {
    const byte = data[at + read]!;
    value = value * 128 + (byte & 0x7f);
    if (!(byte & 0x80)) return [value, at + read + 1];
  }
  throw new Error("malformed UIntBase128");
}

/** The known-tag indexes, in a WOFF2 table directory, of the two tables read here. */
const CMAP = 0;
const NAME = 5;

/**
 * One table of a WOFF2 file, by its known-tag index. WOFF2 stores the tables as one Brotli
 * stream in directory order; cmap and name are never transformed, so they are read as they are.
 */
function woff2Table(path: string, knownTag: number): Buffer {
  const data = readFileSync(path);
  expect(data.toString("latin1", 0, 4), path).toBe("wOF2");
  const tableCount = data.readUInt16BE(12);
  const compressedLength = data.readUInt32BE(20);
  let at = 48;
  const tables: { tag: number; length: number }[] = [];
  for (let table = 0; table < tableCount; table++) {
    const flags = data[at++]!;
    const tag = flags & 0x3f;
    if (tag === 63) at += 4;
    let length: number;
    [length, at] = base128(data, at);
    // glyf (10) and loca (11) are transformed under version 0; any other table under 1 to 3.
    const transformed = tag === 10 || tag === 11 ? flags >> 6 === 0 : flags >> 6 !== 0;
    if (transformed) [length, at] = base128(data, at);
    tables.push({ tag, length });
  }
  const stream = brotliDecompressSync(data.subarray(at, at + compressedLength));
  let offset = 0;
  for (const table of tables) {
    if (table.tag === knownTag) return stream.subarray(offset, offset + table.length);
    offset += table.length;
  }
  throw new Error(`${path} has no table with known tag ${knownTag}`);
}

/**
 * The code points a WOFF2 file maps to a glyph, read from its cmap (Windows Unicode, format 4
 * or 12).
 */
function woff2CodePoints(path: string): Set<number> {
  const cmap = woff2Table(path, CMAP);
  const points = new Set<number>();
  for (let record = 0; record < cmap.readUInt16BE(2); record++) {
    const platform = cmap.readUInt16BE(4 + record * 8);
    const encoding = cmap.readUInt16BE(6 + record * 8);
    if (platform !== 3 || (encoding !== 1 && encoding !== 10)) continue;
    const sub = cmap.subarray(cmap.readUInt32BE(8 + record * 8));
    const format = sub.readUInt16BE(0);
    if (format === 12) {
      for (let group = 0; group < sub.readUInt32BE(12); group++) {
        const first = sub.readUInt32BE(16 + group * 12);
        const last = sub.readUInt32BE(20 + group * 12);
        for (let point = first; point <= last; point++) points.add(point);
      }
    } else if (format === 4) {
      const segments = sub.readUInt16BE(6) / 2;
      const ends = 14;
      const starts = ends + 2 * segments + 2;
      const deltas = starts + 2 * segments;
      const rangeOffsets = deltas + 2 * segments;
      for (let segment = 0; segment < segments; segment++) {
        const first = sub.readUInt16BE(starts + 2 * segment);
        const last = sub.readUInt16BE(ends + 2 * segment);
        const delta = sub.readUInt16BE(deltas + 2 * segment);
        const rangeOffset = sub.readUInt16BE(rangeOffsets + 2 * segment);
        for (let point = first; point <= last && point !== 0xffff; point++) {
          let glyph =
            rangeOffset === 0
              ? point
              : sub.readUInt16BE(rangeOffsets + 2 * segment + rangeOffset + 2 * (point - first));
          if (rangeOffset !== 0 && glyph === 0) continue;
          glyph = (glyph + delta) & 0xffff;
          if (glyph !== 0) points.add(point);
        }
      }
    }
  }
  return points;
}

/** The records of a WOFF2 file's name table, as name ID and text. */
function woff2Names(path: string): { id: number; text: string }[] {
  const name = woff2Table(path, NAME);
  const storage = name.readUInt16BE(4);
  const records: { id: number; text: string }[] = [];
  for (let record = 0; record < name.readUInt16BE(2); record++) {
    const at = 6 + record * 12;
    const start = storage + name.readUInt16BE(at + 10);
    const bytes = Buffer.from(name.subarray(start, start + name.readUInt16BE(at + 8)));
    // Macintosh records (platform 1) are single-byte; Unicode and Windows records are UTF-16BE.
    const text =
      name.readUInt16BE(at) === 1 ? bytes.toString("latin1") : bytes.swap16().toString("utf16le");
    records.push({ id: name.readUInt16BE(at + 6), text });
  }
  return records;
}

const faces = declaredFaces(read("src/design/fonts.css"));
const PACKAGE_SRC =
  /^url\("@fontsource\/([a-z-]+)\/files\/\1-(latin-ext|latin)-(\d{3})-normal\.woff2"\) format\("woff2"\)$/;
const TURKISH_SRC =
  /^url\("\.\/fonts\/([a-z-]+)-(turkish)-(\d{3})-normal\.woff2"\) format\("woff2"\)$/;
const subsetOf = (face: Face) => (face.src.match(PACKAGE_SRC) ?? face.src.match(TURKISH_SRC))?.[2];
const packageOf = (face: Face) => face.family.toLowerCase().replace(/ /g, "-");
const packageRanges = (pkg: string) =>
  JSON.parse(
    readFileSync(join(WEB, "node_modules/@fontsource", pkg, "unicode.json"), "utf-8"),
  ) as Record<string, string>;

/** The file a face's src names, as a path under web/: a package file, or a cut beside fonts.css. */
function fileOf(face: Face): string {
  const url = face.src.match(/^url\("([^"]+)"\)/)?.[1] ?? "";
  return url.startsWith("@fontsource/")
    ? join(WEB, "node_modules", url)
    : join(WEB, "src/design", url);
}

describe("self-hosted fonts", () => {
  it("declares each face the stylesheets ask for, in latin-ext, the Turkish cut and latin, and no other", () => {
    const expected = FACES.flatMap(([family, weight]) =>
      SUBSETS.map((subset) => `${family} ${weight} ${subset}`),
    );
    expect(faces.map((face) => `${face.family} ${face.weight} ${subsetOf(face)}`)).toEqual(
      expected,
    );
  });

  it("points every package face at a woff2 file its package ships, with the package's range", () => {
    for (const face of faces.filter((face) => PACKAGE_SRC.test(face.src))) {
      const [, pkg, subset, weight] = face.src.match(PACKAGE_SRC)!;
      expect(pkg).toBe(packageOf(face));
      expect(weight).toBe(face.weight);
      const packageDir = join(WEB, "node_modules/@fontsource", pkg!);
      expect(existsSync(join(packageDir, "files", `${pkg}-${subset}-${weight}-normal.woff2`))).toBe(
        true,
      );
      const published = packageRanges(pkg!)[subset!]!;
      if (subset === "latin") {
        expect(face.range.replace(/\s/g, ""), `${pkg} ${subset} ${weight}`).toBe(published);
      } else {
        // latin-ext leaves the Turkish letters to the Turkish cut and keeps the rest.
        const rest = rangePoints(published);
        for (const point of TURKISH) rest.delete(point);
        expect(sorted(rangePoints(face.range)), `${pkg} ${subset} ${weight}`).toEqual(sorted(rest));
      }
    }
  });

  it("gives Ğ ğ İ Ş ş to a cut of each face that holds exactly those letters", () => {
    const cuts = faces.filter((face) => TURKISH_SRC.test(face.src));
    expect(cuts).toHaveLength(FACES.length);
    for (const face of cuts) {
      const [, pkg, , weight] = face.src.match(TURKISH_SRC)!;
      expect(pkg).toBe(packageOf(face));
      expect(weight).toBe(face.weight);
      expect(face.range).toBe(TURKISH_RANGE);
      // The cut's letters come from the package's latin-ext file, whose range holds them all.
      const extended = rangePoints(packageRanges(pkg!)["latin-ext"]!);
      for (const point of TURKISH) expect(extended.has(point)).toBe(true);
      const file = join(FONTS, `${pkg}-turkish-${weight}-normal.woff2`);
      expect(sorted(woff2CodePoints(file)), file).toEqual(TURKISH);
    }
  });

  it("draws every face upright and shows fallback text until the file arrives", () => {
    for (const face of faces) {
      expect(face.style).toBe("normal");
      expect(face.display).toBe("swap");
    }
  });

  it("is imported by the entry, names no font host, and preloads the first screen's faces", () => {
    expect(read("src/main.tsx")).toContain('import "./design/fonts.css";');
    const html = read("index.html").replace(/<!--[\s\S]*?-->/g, "");
    expect(html).not.toMatch(/fonts\.(googleapis|gstatic)\.com/);
    expect(html).not.toMatch(/<link[^>]+href="https?:\/\//);
    const preloads = [...html.matchAll(/<link\b([^>]*)>/g)]
      .map(([, attributes]) => attributes!)
      .filter((attributes) => /\brel="preload"/.test(attributes));
    const preloaded = preloads.map((attributes) => {
      const href = attributes.match(/\bhref="([^"]+)"/)?.[1] ?? "";
      expect(attributes, href).toMatch(/\bas="font"/);
      expect(attributes, href).toMatch(/\btype="font\/woff2"/);
      // Without crossorigin the preload is not reused by the face, and the file is fetched twice.
      expect(attributes, href).toMatch(/\scrossorigin(?=[\s=/]|$)/);
      expect(existsSync(join(WEB, href)), href).toBe(true);
      const face = faces.find((face) => fileOf(face) === join(WEB, href));
      expect(face, `${href} is the file of a face fonts.css declares`).toBeDefined();
      return `${face!.family} ${face!.weight} ${subsetOf(face!)}`;
    });
    expect(preloaded.sort()).toEqual(PRELOADED);
  });
});

type Source = { package: string; version: string; source: string; sha256: string };

describe("the cut files", () => {
  const sources: Record<string, Source> = JSON.parse(
    readFileSync(join(FONTS, "sources.json"), "utf-8"),
  );

  /** The package file a cut is taken from, which its name says. */
  function sourceOf(cut: string): Pick<Source, "package" | "source"> {
    if (cut === "allura-signature-400-normal.woff2") {
      return { package: "@fontsource/allura", source: "files/allura-latin-400-normal.woff2" };
    }
    const [, pkg, weight] = cut.match(/^([a-z-]+)-turkish-(\d{3})-normal\.woff2$/) ?? [];
    expect(pkg, `${cut} is a Turkish cut or the signature's`).toBeDefined();
    return {
      package: `@fontsource/${pkg}`,
      source: `files/${pkg}-latin-ext-${weight}-normal.woff2`,
    };
  }

  it("each have a record of the file they were cut from, and every record has its cut", () => {
    const cuts = readdirSync(FONTS).filter((name) => name.endsWith(".woff2"));
    expect(Object.keys(sources).sort()).toEqual(cuts.sort());
    for (const [cut, record] of Object.entries(sources)) {
      expect(record, cut).toMatchObject(sourceOf(cut));
    }
  });

  it("were cut from the package files installed now", () => {
    for (const [cut, record] of Object.entries(sources)) {
      const dir = join(WEB, "node_modules", record.package);
      const installed: { version: string } = JSON.parse(
        readFileSync(join(dir, "package.json"), "utf-8"),
      );
      const digest = createHash("sha256")
        .update(readFileSync(join(dir, record.source)))
        .digest("hex");
      expect(
        digest,
        `${cut} was cut from ${record.package} ${record.version}; ${installed.version} ships ` +
          "another file: rebuild the cuts with python -m scripts.subset_web_fonts",
      ).toBe(record.sha256);
    }
  });

  it("carry no reserved font name and keep their copyright line and license address", () => {
    for (const [cut, record] of Object.entries(sources)) {
      const names = woff2Names(join(FONTS, cut));
      const reserved = RESERVED_NAMES[record.package];
      if (reserved) {
        expect(
          names.filter(({ text }) => text.includes(reserved)),
          cut,
        ).toEqual([]);
      }
      const kept = woff2Names(join(WEB, "node_modules", record.package, record.source)).filter(
        ({ id }) => id === 0 || id === 14,
      );
      expect(kept.length, cut).toBeGreaterThan(0);
      for (const name of kept) expect(names, cut).toContainEqual(name);
    }
  });
});

describe("the opening signature's face", () => {
  const [signature, ...others] = declaredFaces(read("src/design/shell/signatureFace.css"));

  it("is Allura 400, cut to the signature, and declared with the page's stylesheet", () => {
    expect(others).toEqual([]);
    expect(signature).toMatchObject({
      family: "Allura",
      style: "normal",
      weight: "400",
      display: "swap",
      src: 'url("../fonts/allura-signature-400-normal.woff2") format("woff2")',
    });
    // The opening imports the face statically and the app imports the opening statically, so
    // the face is in the stylesheet the page loads first and its file is requested as the cover
    // first lays out the signature, not after a stylesheet of its own has arrived.
    expect(read("src/design/shell/OpeningMark.tsx")).toMatch(/^import "\.\/signatureFace\.css";$/m);
    expect(read("src/app/App.tsx")).toMatch(
      /^import \{ OpeningMark \} from "\.\.\/design\/shell\/OpeningMark";$/m,
    );
  });

  it("holds every letter the signature shows", () => {
    const markup = read("src/design/shell/OpeningMark.tsx");
    const lines = [...markup.matchAll(/className=\{styles\.signature(?:Name|Line)\}>([^<]+)</g)];
    expect(lines.map(([, text]) => text)).toEqual(["MyManDev", "Still Building"]);
    const held = woff2CodePoints(join(FONTS, "allura-signature-400-normal.woff2"));
    for (const [, text] of lines) {
      for (const letter of text!) expect(held.has(letter.codePointAt(0)!), letter).toBe(true);
    }
  });
});
