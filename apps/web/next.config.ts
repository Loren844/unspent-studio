import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

const API = process.env.UNSPENT_API ?? "http://127.0.0.1:8420";

export default function config(phase: string): NextConfig {
  const shared: NextConfig = {
    trailingSlash: true,
    images: { unoptimized: true },
    agentRules: false,
    experimental: { agentUpgrade: false },
  };
  // A static export cannot have rewrites, and only development needs them: in production the
  // Python server delivers both the pages and the API.
  if (phase === PHASE_DEVELOPMENT_SERVER) {
    return {
      ...shared,
      // The API has no trailing slashes, so they must not be added before proxying.
      skipTrailingSlashRedirect: true,
      rewrites: () =>
        Promise.resolve([{ source: "/api/:path*", destination: `${API}/api/:path*` }]),
    };
  }
  // The build is committed. A constant id keeps it identical when nothing changed.
  return { ...shared, output: "export", generateBuildId: () => "studio" };
}
