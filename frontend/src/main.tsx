import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Route, Routes } from 'react-router-dom';
// 같은 우선순위의 규칙은 뒤에 있는 파일이 이긴다. 순서를 바꾸면 화면이 달라진다.
// Later files win for rules of equal specificity, so this order is part of the design.
import './styles/base.css';
import './styles/theme.css';
import './styles/replay.css';
import './styles/modelEvidence.css';
import './styles/modelErrors.css';
import './styles/ops.css';
import './styles/payment.css';
import { App } from './App';
import { ThemeSelector } from './shared/theme';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="*" element={<App />} />
      </Routes>
      <ThemeSelector />
    </BrowserRouter>
  </StrictMode>,
);
