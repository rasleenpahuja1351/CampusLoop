import type { NextConfig } from "next";

// Static export: the whole app is plain HTML/JS, so it runs on Netlify or Cloudflare Pages
// free plans with no server. All data comes from the FastAPI backend (NEXT_PUBLIC_API_URL).
const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
