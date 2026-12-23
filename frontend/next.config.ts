import type { NextConfig } from "next";

const API = process.env.API_INTERNAL_URL || "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  // Same-origin API: the browser talks to /api/* on the web origin, so the httpOnly session cookie
  // is first-party. Long-lived SSE streams connect to the API origin directly (see lib/api.ts).
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
  poweredByHeader: false,
  devIndicators: { position: "bottom-right" },
};

export default nextConfig;
