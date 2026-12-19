/**
 * The last poster as an image for the group chat: the same colours, faces and figures, drawn
 * at a phone screen's size. The colours are read from the poster on the page, so the two
 * cannot part.
 */

import { figurePaths, POSES } from "../../../design/scene/matchFigures";

const [WIDTH, HEIGHT, EDGE] = [1080, 1920, 72];
const POSTER_FACE = '"Bebas Neue"';
const TEXT_FACE = '"Space Grotesk"';

export interface PosterSummary {
  title: string;
  team: string;
  manager: string;
  rows: readonly (readonly [label: string, value: string])[];
  address: string;
}

export async function summaryImage(poster: HTMLElement, summary: PosterSummary): Promise<Blob> {
  const { title, team, manager, rows, address } = summary;
  const letters = [title, team, manager, address, ...rows.flat()].join("");
  // A canvas draws with whatever face is loaded, and never waits for one.
  await Promise.all(
    [`400 100px ${POSTER_FACE}`, `600 40px ${TEXT_FACE}`].map((face) =>
      document.fonts.load(face, letters + letters.toLocaleUpperCase("tr")),
    ),
  );
  const look = getComputedStyle(poster);
  const canvas = document.createElement("canvas");
  [canvas.width, canvas.height] = [WIDTH, HEIGHT];
  const draw = canvas.getContext("2d");
  if (draw === null) throw new Error("This browser has no canvas.");
  draw.fillStyle = look.backgroundColor;
  draw.fillRect(0, 0, WIDTH, HEIGHT);

  const { near, far, seams } = figurePaths(POSES.cheer);
  draw.save();
  draw.translate(690, 1290);
  draw.scale(4.4, 4.4);
  const figure = poster.querySelector("svg");
  const part = (selector: string) => figure && getComputedStyle(figure.querySelector(selector)!);
  draw.fillStyle = part("path:nth-of-type(1)")?.fill ?? look.color;
  draw.fill(new Path2D(far));
  draw.fillStyle = part("path:nth-of-type(2)")?.fill ?? look.color;
  draw.fill(new Path2D(near));
  draw.strokeStyle = look.backgroundColor;
  draw.lineWidth = 3;
  draw.stroke(new Path2D(seams));
  draw.restore();

  const write = (
    text: string,
    y: number,
    { face, size, right = false }: { face: string; size: number; right?: boolean },
  ) => {
    draw.font = `${face === POSTER_FACE ? 400 : 600} ${size}px ${face}`;
    draw.textAlign = right ? "right" : "left";
    const room = WIDTH - 2 * EDGE;
    const wide = draw.measureText(text).width;
    // A long name is set smaller and keeps to its line.
    if (wide > room)
      draw.font = draw.font.replace(`${size}px`, `${Math.floor((size * room) / wide)}px`);
    draw.fillText(text, right ? WIDTH - EDGE : EDGE, y);
  };
  const upper = (text: string) => text.toLocaleUpperCase(document.documentElement.lang || "tr");
  draw.fillStyle = look.color;
  write(upper(title), 190, { face: POSTER_FACE, size: 104 });
  write(upper(team), 400, { face: POSTER_FACE, size: 220 });
  write(manager, 480, { face: TEXT_FACE, size: 46 });
  rows.forEach(([label, value], index) => {
    const y = 680 + index * 168;
    write(label, y, { face: TEXT_FACE, size: 54 });
    write(value, y + 6, { face: POSTER_FACE, size: 140, right: true });
    draw.fillRect(EDGE, y + 38, WIDTH - 2 * EDGE, 4);
  });
  write(address, HEIGHT - 90, { face: TEXT_FACE, size: 44 });

  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob === null ? reject(new Error("The image is empty.")) : resolve(blob)),
      "image/png",
    ),
  );
}
