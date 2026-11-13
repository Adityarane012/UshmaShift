import path from "node:path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // The repo root holds the Python project; tell Next where this app's files start.
  outputFileTracingRoot: path.join(__dirname),
  turbopack: { root: path.join(__dirname) },
  reactStrictMode: true,
  poweredByHeader: false,
};

export default nextConfig;
