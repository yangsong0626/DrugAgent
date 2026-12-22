import fs from "node:fs";
import path from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const ketcherNested = (pkg: string) => path.resolve(__dirname, `node_modules/ketcher-react/node_modules/${pkg}`);
const alias: Record<string, string> = {};
for (const pkg of ["draft-js", "immutable"]) {
  const candidate = ketcherNested(pkg);
  if (fs.existsSync(candidate)) alias[pkg] = candidate;
}

export default defineConfig({
  plugins: [react()],
  resolve: { alias },
  define: {
    global: "globalThis",
    "process.env": {},
  },
  server: {
    port: 5173,
  },
});
