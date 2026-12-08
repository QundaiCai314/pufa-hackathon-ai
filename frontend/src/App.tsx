import React, { useEffect, useState } from 'react';
import { App as AntApp, Button, Drawer, Menu } from 'antd';
import {
  DatabaseOutlined, DeleteOutlined, FileTextOutlined, HomeOutlined, LogoutOutlined, MenuOutlined,
  MessageOutlined, PlusOutlined, SettingOutlined, VideoCameraOutlined, InboxOutlined,
} from '@ant-design/icons';
import Login from './pages/Login';
import Home from './pages/Home';
import Chat from './pages/Chat';
import Documents from './pages/Documents';
import Library from './pages/Library';
import LiveAssistant from './pages/LiveAssistant';
import Admin from './pages/Admin';
import Databases from './pages/Databases';
import Inventory from './pages/Inventory';

const API = process.env.REACT_APP_API_URL || 'http://localhost:8000';
const AUTH_KEY = 'business_support_auth';
const getAuth = () => { try { return JSON.parse(localStorage.getItem(AUTH_KEY) || 'null'); } catch { return null; } };

type Page = 'home' | 'chat' | 'library' | 'documents' | 'live' | 'admin' | 'databases' | 'inventory';
const PAGE_NAMES: Record<Page, string> = {
  home: '首页', chat: '智能客服', library: '企业资料', documents: 'PDF 知识库',
  live: '直播助手', admin: '管理后台', databases: '数据库管理', inventory: '库存管理',
};

interface SidebarSession {
  id: string;
  session_name: string;
  created_at: string;
  updated_at: string;
}

export default function App() {
  const { message } = AntApp.useApp();
  const [auth, setAuth] = useState(getAuth);
  const [page, setPage] = useState<Page>('home');
  const [preset, setPreset] = useState<string>();
  const [sessions, setSessions] = useState<SidebarSession[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [brand, setBrand] = useState('AI 客服');
  const [navOpen, setNavOpen] = useState(false);
  const isAdmin = !!auth?.user?.is_admin;
  const token = auth?.token;
  const headers = { Authorization: `Bearer ${token}` };

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    fetch(`${API}/api/v1/auth/sessions`, { headers: { Authorization: `Bearer ${token}` }, signal: controller.signal })
      .then(response => response.ok ? response.json() : null)
      .then(data => { if (data) setSessions(data.sessions || []); })
      .catch(() => {});
    return () => controller.abort();
  }, [token]);

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${API}/api/v1/info`, { signal: controller.signal })
      .then(response => response.ok ? response.json() : null)
      .then(data => { if (data?.app_name) setBrand(data.app_name); })
      .catch(() => {});
    return () => controller.abort();
  }, []);

  useEffect(() => { document.title = brand; }, [brand]);

  const navigate = (next: Page) => { setPage(next); setNavOpen(false); };
  const goChat = (text?: string, id?: string) => {
    setPreset(text);
    setSessionId(id || null);
    navigate('chat');
  };
  const logout = () => {
    localStorage.removeItem(AUTH_KEY);
    setAuth(null);
    setSessions([]);
    setSessionId(null);
    setPreset(undefined);
    navigate('home');
    message.success('已退出登录');
  };

  if (!token) return <Login brandName={brand} onLogin={data => {
    localStorage.setItem(AUTH_KEY, JSON.stringify(data));
    setAuth(data);
  }} />;

  const createSession = async () => {
    try {
      const response = await fetch(`${API}/api/v1/auth/sessions`, {
        method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_name: '新对话', assistant_role: 'customer_service' }),
      });
      if (!response.ok) throw new Error();
      const session: SidebarSession = (await response.json()).session;
      setSessions(current => [session, ...current]);
      goChat(undefined, session.id);
    } catch { message.error('创建对话失败'); }
  };

  const deleteSession = async (id: string) => {
    try {
      const response = await fetch(`${API}/api/v1/auth/sessions/${id}`, { method: 'DELETE', headers });
      if (!response.ok) throw new Error();
      setSessions(current => current.filter(session => session.id !== id));
      if (sessionId === id) setSessionId(null);
      message.success('已删除对话');
    } catch { message.error('删除失败'); }
  };

  const sidebar = (
    <div className="sidebar-content">
      <button className="workspace-brand" type="button" onClick={() => navigate('home')}>
        <span className="brand-mark" aria-hidden="true"><MessageOutlined /></span>
        <span>{brand}</span>
      </button>
      <Button type="primary" icon={<PlusOutlined />} onClick={createSession} block>新对话</Button>
      <nav aria-label="工作台">
        <Menu mode="inline" selectedKeys={[page === 'documents' ? 'library' : page]} onClick={({ key }) => navigate(key as Page)}
          items={[
            { key: 'home', icon: <HomeOutlined />, label: PAGE_NAMES.home },
            { key: 'chat', icon: <MessageOutlined />, label: PAGE_NAMES.chat },
            ...(isAdmin ? [
              { key: 'library', icon: <FileTextOutlined />, label: PAGE_NAMES.library },
              { key: 'live', icon: <VideoCameraOutlined />, label: PAGE_NAMES.live },
              { key: 'inventory', icon: <InboxOutlined />, label: PAGE_NAMES.inventory },
              { key: 'admin', icon: <SettingOutlined />, label: PAGE_NAMES.admin },
              { key: 'databases', icon: <DatabaseOutlined />, label: PAGE_NAMES.databases },
            ] : []),
          ]}
        />
      </nav>
      <section className="sidebar-history">
        <h2>最近对话</h2>
        <div className="sidebar-history-list">
          {!sessions.length && <div className="sidebar-history-empty">暂无历史记录</div>}
          {sessions.slice(0, 12).map(session => {
            const title = session.session_name || '新对话';
            const active = session.id === sessionId && page === 'chat';
            return (
              <div className={`sidebar-history-item ${active ? 'is-active' : ''}`} key={session.id}>
                <button type="button" className="sidebar-history-name" title={title} aria-current={active ? 'page' : undefined}
                  onClick={() => goChat(undefined, session.id)}>{title}</button>
                <Button type="text" size="small" icon={<DeleteOutlined />} className="sidebar-history-delete"
                  aria-label={`删除对话 ${title}`} onClick={() => void deleteSession(session.id)} />
              </div>
            );
          })}
        </div>
      </section>
      <div className="sidebar-profile">
        <span className="sidebar-avatar" aria-hidden="true">{(auth.user?.username || 'U')[0].toUpperCase()}</span>
        <span className="sidebar-user"><strong>{auth.user?.username}</strong><span>{isAdmin ? '管理员' : '客户'}</span></span>
        <Button type="text" icon={<LogoutOutlined />} onClick={logout} title="退出" aria-label="退出" />
      </div>
    </div>
  );

  return (
    <div className="workspace-shell">
      <aside className="workspace-sidebar">{sidebar}</aside>
      <Drawer open={navOpen} onClose={() => setNavOpen(false)} placement="left" width={268} title="工作台导航"
        styles={{ body: { padding: 0 } }}>
        {sidebar}
      </Drawer>
      <div className="workspace-body">
        <div className="workspace-topbar">
          <Button className="mobile-menu-toggle" type="text" icon={<MenuOutlined />} aria-label="打开导航" onClick={() => setNavOpen(true)} />
          <span className="workspace-topbar-root">工作台</span>
          <span aria-hidden="true" className="workspace-topbar-divider">/</span>
          <strong>{PAGE_NAMES[page]}</strong>
        </div>
        <main className="workspace-main">
          {page === 'home' && <Home isAdmin={isAdmin} onStartChat={goChat} onOpenDocs={() => navigate('library')} onOpenLive={() => navigate('live')} />}
          {page === 'chat' && <Chat token={token} preset={preset} initialSessionId={sessionId} onSessionsChange={setSessions} />}
          {page === 'library' && isAdmin && <Library token={token} openPdf={() => navigate('documents')} />}
          {page === 'documents' && isAdmin && <Documents auth={auth} isAdmin={isAdmin} backToLibrary={() => navigate('library')} />}
          {page === 'live' && isAdmin && <LiveAssistant token={token} brand={brand} />}
          {page === 'admin' && isAdmin && <Admin auth={auth} />}
          {page === 'databases' && isAdmin && <Databases token={token} openLibrary={() => navigate('library')} openInventory={() => navigate('inventory')} />}
          {page === 'inventory' && isAdmin && <Inventory token={token} />}
        </main>
      </div>
    </div>
  );
}
