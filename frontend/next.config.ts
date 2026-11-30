import type { NextConfig } from "next";

const isDev = process.env.NODE_ENV === "development";
const backendUrl = process.env.BACKEND_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  // Static export can't use rewrites; only proxy /api to the backend in `next dev`.
  ...(isDev
    ? {
        // trailingSlash would otherwise 308 /api/x -> /api/x/ before the proxy runs.
        skipTrailingSlashRedirect: true,
        // gzip would buffer the proxied SSE stream (/api/stream/prices).
        compress: false,
        async rewrites() {
          return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
        },
      }
    : {}),
};

export default nextConfig;
