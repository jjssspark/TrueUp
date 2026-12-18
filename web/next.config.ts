import type { NextConfig } from "next";

// 미리 만든 페이지에는 요청마다 바뀌는 nonce를 넣을 수 없어서 'unsafe-inline'을 쓴다
const devOnly = process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : "";
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${devOnly}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "frame-ancestors 'none'",
  "object-src 'none'",
  "base-uri 'self'",
].join("; ");

const config: NextConfig = {
  // 빌드할 때 API 서버가 자고 있으면 깨는 데 1분쯤 걸린다
  staticPageGenerationTimeout: 180,
  poweredByHeader: false,
  headers: async () => [
    {
      source: "/:path*",
      headers: [
        { key: "Content-Security-Policy", value: csp },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
      ],
    },
  ],
};

export default config;
