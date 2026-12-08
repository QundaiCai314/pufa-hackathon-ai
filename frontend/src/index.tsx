import React from 'react';
import ReactDOM from 'react-dom/client';
import { App as AntApp, ConfigProvider } from 'antd';
import App from './App';
import { LiveStage } from './pages/LiveAssistant';
import './index.css';

const root = ReactDOM.createRoot(
  document.getElementById('root') as HTMLElement
);
const stageId = new URL(window.location.href).searchParams.get('live-stage') || '';

root.render(
  <React.StrictMode>
    <ConfigProvider theme={{
      token: {
        colorPrimary: '#227354', colorLink: '#227354', colorText: '#1a2b24', colorTextSecondary: '#576b61',
        colorBorder: '#dbe5dd', colorBgLayout: '#f5f7f4', borderRadius: 8, controlHeight: 38,
        fontFamily: 'Inter, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif',
      },
      components: {
        Menu: { itemBg: 'transparent', itemHeight: 40, itemSelectedBg: '#e2f1e7', itemSelectedColor: '#164936' },
        Table: { headerBg: '#f2f6f1' },
      },
    }}>
      <AntApp>
        {/^[a-f0-9]{32}$/.test(stageId) ? <LiveStage stageId={stageId} /> : <App />}
      </AntApp>
    </ConfigProvider>
  </React.StrictMode>
);
