// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { NextConfig } from "next";

// The browser only ever talks to this origin; /api/* is proxied to FastAPI so the
// session cookie stays first-party (ADR-0006).
const API_ORIGIN = process.env.ATLAS_API_ORIGIN ?? "http://localhost:8100";
const dev = process.env.NODE_ENV !== "production";

// Nonce-based script CSP is a Slice 9 hardening item; until then inline scripts are
// allowed (Next.js hydration) but everything else is locked to this origin.
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: https://lh3.googleusercontent.com",
  "font-src 'self'",
  // MapLibre renders tiles in web workers.
  "worker-src 'self' blob:",
  "child-src 'self' blob:",
  `connect-src 'self'${dev ? " ws:" : ""}`,
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
].join("; ");

const nextConfig: NextConfig = {
  output: "standalone",
  // scripts/share.sh builds a second copy (pointed at the shared API) into its own folder.
  distDir: process.env.ATLAS_NEXT_DIST ?? ".next",
  // This app has its own lockfile; don't let Next infer a workspace root above the repo.
  turbopack: { root: process.cwd() },
  poweredByHeader: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_ORIGIN}/api/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/((?!api/).*)",
        headers: [
          { key: "Content-Security-Policy", value: csp },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        ],
      },
    ];
  },
};

export default nextConfig;
