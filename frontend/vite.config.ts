/**
 * 개발 서버 설정: /api는 관리자 API, /pay는 결제 API로 넘김 / Dev server: /api → admin API, /pay → payment API
 * - 결제 키(FRAUDOPS_PG_KEY), 모의 인증 키(FRAUDOPS_PASS_DEMO_KEY), 이메일 시연 토큰(FRAUDOPS_EMAIL_DEMO_TOKEN)은
 *   PC 환경변수에서 읽어 서버 쪽에서만 붙임. Keys and the demo token are added server-side only; never in the browser bundle.
 * 실행 / Run: frontend/run-dev.ps1
 */
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { replayRows } from './replayRows';

const adminOrigin = process.env.FRAUDOPS_API_ORIGIN || 'http://127.0.0.1:8000';
const payOrigin = process.env.FRAUDOPS_PAY_ORIGIN || adminOrigin;

export default defineConfig({
  plugins: [react(), replayRows()],
  server: {
    host: 'localhost',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: adminOrigin, changeOrigin: true, rewrite: p => p.replace(/^\/api/, '') },
      // '^/pay/'로 써야 /payment 화면 주소는 프록시로 안 넘어감 / Regex keeps the /payment page out of the proxy
      '^/pay/': {
        target: payOrigin,
        changeOrigin: true,
        rewrite: p => p.replace(/^\/pay/, ''),
        configure: proxy =>
          proxy.on('proxyReq', (req, incoming) => {
            // 모의 인증 결과 경로는 시연 키, 나머지는 결제 키 (vite가 /pay를 먼저 떼므로 둘 다 확인) / Demo PASS path uses the demo key
            const demo = /^(\/pay)?\/demo\/pass\//.test(incoming.url || '');
            const key = demo ? process.env.FRAUDOPS_PASS_DEMO_KEY : process.env.FRAUDOPS_PG_KEY;
            req.removeHeader('x-api-key');
            req.removeHeader('authorization');
            if (key) req.setHeader('X-API-Key', key);
            // 이메일 인증 결제는 시연 계정 토큰이 필요 / Email OTP checkout needs the demo account token
            const token = process.env.FRAUDOPS_EMAIL_DEMO_TOKEN;
            if (!demo && token) req.setHeader('Authorization', `Bearer ${token}`);
          }),
      },
    },
  },
});
