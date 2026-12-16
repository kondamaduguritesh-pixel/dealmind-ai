import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Keep file tracing scoped to this frontend package despite unrelated lockfiles above it.
  outputFileTracingRoot: process.cwd(),
};

export default nextConfig;
