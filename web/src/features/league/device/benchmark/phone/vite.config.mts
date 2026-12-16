import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";

/** The phone reading's page, with relative paths so that any host can serve its folder. */
export default defineConfig({
  root: fileURLToPath(new URL(".", import.meta.url)),
  base: "./",
  publicDir: false,
  build: {
    target: "es2023",
    outDir: fileURLToPath(
      new URL("../../../../../../../.codex-tmp/device-phone-w3/site", import.meta.url),
    ),
    emptyOutDir: true,
  },
  worker: { format: "es" },
});
