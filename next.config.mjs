/** @type {import('next').NextConfig} */
const nextConfig = {
  eslint: {
    ignoreDuringBuilds: true
  },
  typescript: {
    ignoreBuildErrors: true
  },
  poweredByHeader: false,
  images: {
    remotePatterns: [
      {
        protocol: "https",
        hostname: "images.unsplash.com"
      },
      {
        protocol: "https",
        hostname: "files.kolky.sk"
      }
    ]
  },
  async redirects() {
    return [
      // Mestská liga lives on its own site; the in-app page was empty.
      { source: "/city-league", destination: "https://mskl.kolkyhlohovec.com", permanent: false },
      { source: "/city-league/:path*", destination: "https://mskl.kolkyhlohovec.com/:path*", permanent: false }
    ];
  },
  async rewrites() {    const fastApiUrl = process.env.FASTAPI_URL;
    if (!fastApiUrl) return [];
    const api = fastApiUrl.replace(/\/$/, "");

    return {
      beforeFiles: [
        { source: "/api/club-data", destination: `${api}/api/club-data` },
        { source: "/api/admin/live-data", destination: `${api}/api/admin/live-data` },
        { source: "/api/admin/tournament-registrations", destination: `${api}/api/admin/tournament-registrations` },
        { source: "/api/admin/tournament-registrations/:path*", destination: `${api}/api/admin/tournament-registrations/:path*` },
        { source: "/api/tournament-registrations", destination: `${api}/api/tournament-registrations` },
        { source: "/api/members/ensure", destination: `${api}/api/members/ensure` },
        { source: "/api/tournament-registrations/:path*", destination: `${api}/api/tournament-registrations/:path*` },
        { source: "/api/payments/checkout", destination: `${api}/api/payments/checkout` },
        { source: "/api/import/kolky", destination: `${api}/api/import/kolky` }
      ]
    };
  }
};

export default nextConfig;
