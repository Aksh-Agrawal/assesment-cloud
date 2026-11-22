import type { NextConfig } from "next";
import path from "node:path";

const repositoryRoot = path.resolve(__dirname, "..");
const config: NextConfig = {
  poweredByHeader: false,
  distDir: process.env.QUESTRAA_NEXT_DIST_DIR || ".next",
  // The canonical learning contract is shared with the backend in ../schemas.
  turbopack: { root: repositoryRoot },
  outputFileTracingRoot: repositoryRoot,
};
export default config;
