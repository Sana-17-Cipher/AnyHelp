import type { NextConfig } from "next";

const publicWebUrl = process.env.ANYHELP_WEB_URL;

const nextConfig: NextConfig = {
  allowedDevOrigins: publicWebUrl ? [new URL(publicWebUrl).hostname] : [],
  cacheComponents: true,
  partialPrefetching: true,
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
