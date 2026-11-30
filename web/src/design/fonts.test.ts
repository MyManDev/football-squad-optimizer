/**
 * The site serves its own type: fonts.css declares the faces, the build copies the files into
 * assets/, and no reader's browser asks a font host for anything. This holds fonts.css to the
 * packages it points into (every face names a woff2 file the package ships, with the unicode
 * range the package publishes for that subset) and holds index.html and the entry to that
 * arrangement, so the remote stylesheet cannot come back beside the local one.
 */
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { brotliDecompressSync } from "node:zlib";

import { describe, expect, it } from "vitest";

const WEB = join(__dirname, "../..");
const read = (relative: string) => readFileSync(join(WEB, relative), "utf-8");

/** The faces the stylesheets ask for; each comes as latin-ext, the Turkish cut, then latin. */
const FACES = [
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

/**
 * The code points a WOFF2 file maps to a glyph, read from its cmap (Windows Unicode, format 4
 * or 12). WOFF2 stores the tables as one Brotli stream in directory order; cmap is never
 * transformed, so it is read as it is.
 */
function woff2CodePoints(path: string): Set<number> {
  const data = readFileSync(path);
  expect(data.toString("latin1", 0, 4), path).toBe("wOF2");
  const tableCount = data.readUInt16BE(12);
  const compressedLength = data.readUInt32BE(20);
  let at = 48;
  const tables: { cmap: boolean; length: number }[] = [];
  for (let table = 0; table < tableCount; table++) {
    const flags = data[at++]!;
    const tag = flags & 0x3f;
    if (tag === 63) at += 4;
    let length: number;
    [length, at] = base128(data, at);
    // glyf (10) and loca (11) are transformed under version 0; any other table under 1 to 3.
    const transformed = tag === 10 || tag === 11 ? flags >> 6 === 0 : flags >> 6 !== 0;
    if (transformed) [length, at] = base128(data, at);
    tables.push({ cmap: tag === 0, length });
  }
  const stream = brotliDecompressSync(data.subarray(at, at + compressedLength));
  let offset = 0;
  for (const table of tables) {
    if (table.cmap) return cmapPoints(stream.subarray(offset, offset + table.length));
    offset += table.length;
  }
  throw new Error(`${path} has no cmap`);
}

function cmapPoints(cmap: Buffer): Set<number> {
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
      const file = join(WEB, "src/design/fonts", `${pkg}-turkish-${weight}-normal.woff2`);
      expect(sorted(woff2CodePoints(file)), file).toEqual(TURKISH);
    }
  });

  it("draws every face upright and shows fallback text until the file arrives", () => {
    for (const face of faces) {
      expect(face.style).toBe("normal");
      expect(face.display).toBe("swap");
    }
  });

  it("is imported by the entry, and index.html names no font host and preloads files that exist", () => {
    expect(read("src/main.tsx")).toContain('import "./design/fonts.css";');
    const html = read("index.html");
    expect(html).not.toMatch(/fonts\.(googleapis|gstatic)\.com/);
    expect(html).not.toMatch(/<link[^>]+href="https?:\/\//);
    const preloads = [...html.matchAll(/<link[^>]*rel="preload"[^>]*href="([^"]+)"/g)];
    expect(preloads.length).toBeGreaterThan(0);
    for (const [, href] of preloads) expect(existsSync(join(WEB, href!)), href).toBe(true);
  });
});

describe("the opening signature's face", () => {
  const [signature, ...others] = declaredFaces(read("src/design/shell/signatureFace.css"));

  it("is Allura 400, cut to the signature, and loaded only by the opening", () => {
    expect(others).toEqual([]);
    expect(signature).toMatchObject({
      family: "Allura",
      style: "normal",
      weight: "400",
      display: "swap",
      src: 'url("../fonts/allura-signature-400-normal.woff2") format("woff2")',
    });
    expect(read("src/design/shell/OpeningMark.tsx")).toContain('import("./signatureFace.css")');
  });

  it("holds every letter the signature shows", () => {
    const markup = read("src/design/shell/OpeningMark.tsx");
    const lines = [...markup.matchAll(/className=\{styles\.signature(?:Name|Line)\}>([^<]+)</g)];
    expect(lines.map(([, text]) => text)).toEqual(["MyManDev", "Still Building"]);
    const held = woff2CodePoints(join(WEB, "src/design/fonts/allura-signature-400-normal.woff2"));
    for (const [, text] of lines) {
      for (const letter of text!) expect(held.has(letter.codePointAt(0)!), letter).toBe(true);
    }
  });
});
