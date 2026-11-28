#!/usr/bin/env node
/**
 * Preflight for `npm run dev` / `npm run build`.
 *
 * Vite reports a missing dependency as "Failed to resolve import" inside a file
 * that clearly does import it, which reads like a code error. It is almost
 * always a stale node_modules after package.json gained a dependency (the 3D
 * cockpit added three, @react-three/fiber and @react-three/drei).
 *
 * Resolution is done on the filesystem, not with require.resolve: several of
 * these packages use "exports" maps that do not expose their package.json.
 */
import { existsSync } from "node:fs";
import { join } from "node:path";

const required = ["three", "@react-three/fiber", "@react-three/drei", "framer-motion", "recharts"];

const missing = required.filter(
  (name) => !existsSync(join(process.cwd(), "node_modules", name, "package.json")),
);

if (missing.length > 0) {
  console.error(
    [
      "",
      "  Missing frontend dependencies: " + missing.join(", "),
      "",
      "  node_modules is out of date with package.json. Install once, then retry:",
      "",
      "      npm ci        # or: npm install",
      "",
      "  This is not a source error: the imports exist in package.json.",
      "",
    ].join("\n"),
  );
  process.exit(1);
}
