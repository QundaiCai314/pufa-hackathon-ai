import React from 'react';
import ReactDOM from 'react-dom/client';
import { App as AntApp } from 'antd';
import App from './App';
import { LiveStage } from './pages/LiveAssistant';
import './index.css';

const root = ReactDOM.createRoot(
  document.getElementById('root') as HTMLElement
);
const stageId = new URL(window.location.href).searchParams.get('live-stage') || '';

root.render(
  <React.StrictMode>
    <AntApp>
      {/^[a-f0-9]{32}$/.test(stageId) ? <LiveStage stageId={stageId} /> : <App />}
    </AntApp>
  </React.StrictMode>
);
