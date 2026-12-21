import { defineConfig } from "vite";
import { viteSingleFile } from "vite-plugin-singlefile";
import { readFileSync } from "node:fs";

export default defineConfig(({ mode }) => ({
  plugins: [viteSingleFile()],
  define: {
    __SAMPLE__:
      mode === "snapshot" ? readFileSync("sample.json", "utf8") : "null",
  },
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
}));
