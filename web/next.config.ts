import type { NextConfig } from "next"

const nextConfig: NextConfig = {
  // Self-contained server for the Docker image (web/Dockerfile).
  output: "standalone",
  // Statements up to 8 MB (finance/uploads.py) plus form overhead; images are smaller.
  experimental: { serverActions: { bodySizeLimit: "9mb" } },
  async redirects() {
    return [
      // People and Services moved out of Settings into Admin, and Services became Connections.
      { source: "/settings/people", destination: "/admin/people", permanent: false },
      ...["/settings/services", "/admin/services"].map((source) => ({ source, destination: "/admin/connections", permanent: false })),
      // Analytics became Spending; old bookmarks keep working.
      { source: "/analytics/:path*", destination: "/spending/:path*", permanent: false },
    ]
  },
  // Private local tool: never cache pages, never let crawlers index.
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Cache-Control", value: "private, no-store" },
          { key: "X-Robots-Tag", value: "noindex, nofollow" },
        ],
      },
      // The same few logos stand in every list. The uploaded ones (/api/brand-logo) are kept a week too: their address changes with the picture.
      ...["/brands/:path*", "/api/brand-logo/:path*"].map((source) => ({ source, headers: [{ key: "Cache-Control", value: "private, max-age=604800" }] })),
    ]
  },
}

export default nextConfig
