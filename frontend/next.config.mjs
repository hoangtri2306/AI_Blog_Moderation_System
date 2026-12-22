/** @type {import('next').NextConfig} */
const nextConfig = {
  // Cho phép HMR từ IP mạng nội bộ (Hamachi, LAN, etc.)
  allowedDevOrigins: ['26.180.164.98'],

  // Tắt warning "multiple lockfiles"
  turbopack: {
    root: '../',
  },
};

export default nextConfig;
