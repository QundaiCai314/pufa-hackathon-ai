import React, { useEffect, useRef, useState } from 'react';
import { App, Button, Empty, Input, Spin, Tag, Typography } from 'antd';
import { ArrowUpOutlined } from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import WorkspaceHeader from '../WorkspaceHeader';

const API = process.env.REACT_APP_API_URL || 'http://localhost:8000';

interface Source {
  doc: string;
  page: number;
}

interface Message {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  metadata?: { results?: Source[]; handoff?: boolean };
}

interface Session {
  id: string;
  session_name: string;
  created_at: string;
  updated_at: string;
}

interface Props {
  token: string;
  initialSessionId: string | null;
  preset?: string;
  onSessionsChange: (sessions: Session[]) => void;
}

export default function Chat({ token, initialSessionId, preset, onSessionsChange }: Props) {
  const { message } = App.useApp();
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState(preset || '');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const session = useRef(initialSessionId);
  const view = useRef(0);
  const sending = useRef(false);
  const bottom = useRef<HTMLDivElement>(null);

  const request = async (path: string, method = 'GET', body?: object, signal?: AbortSignal) => {
    const response = await fetch(`${API}/api/v1${path}`, {
      method, signal,
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '请求失败');
    return data;
  };

  useEffect(() => {
    const controller = new AbortController();
    view.current += 1;
    session.current = initialSessionId;
    setMessages([]);
    setInput(preset || '');
    setLoading(Boolean(initialSessionId));
    if (initialSessionId) {
      request(`/auth/sessions/${initialSessionId}/messages`, 'GET', undefined, controller.signal)
        .then(data => setMessages(data.messages || []))
        .catch(() => { if (!controller.signal.aborted) message.error('无法加载对话记录'); })
        .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }
    return () => {
      view.current += 1;
      controller.abort();
    };
  }, [initialSessionId, preset]); // Session changes define a fresh view.

  useEffect(() => { bottom.current?.scrollIntoView({ block: 'nearest' }); }, [messages, busy]);

  const send = async (value = input) => {
    const query = value.trim();
    if (!query || sending.current || loading) return;
    sending.current = true;
    setBusy(true);
    const currentView = view.current;
    const history = messages.slice(-6).map(({ role, content }) => ({ role, content }));

    try {
      let id = session.current;
      if (!id) {
        const created = await request('/auth/sessions', 'POST', { session_name: query.slice(0, 24) });
        id = created.session.id;
        if (currentView === view.current) session.current = id;
      }
      const question = await request(`/auth/sessions/${id}/messages`, 'POST', { role: 'user', content: query });
      if (currentView === view.current) {
        setMessages(previous => [...previous, { id: question.message.id, role: 'user', content: query }]);
        setInput('');
      }
      void request('/auth/sessions').then(data => onSessionsChange(data.sessions || [])).catch(() => {});
      const answer = await request('/rag/chat', 'POST', { query, history, session_id: id });
      const saved = await request(`/auth/sessions/${id}/messages`, 'POST', {
        role: 'assistant',
        content: answer.answer,
        metadata: { results: answer.results, handoff: answer.handoff },
      });
      if (currentView === view.current) {
        setMessages(previous => [...previous, {
          id: saved.message.id, role: 'assistant', content: answer.answer,
          metadata: { results: answer.results, handoff: answer.handoff },
        }]);
      }
    } catch (error) {
      if (currentView === view.current) {
        message.error(error instanceof Error ? error.message : '请求失败，请重试');
        setInput(query);
      }
    } finally {
      sending.current = false;
      setBusy(false);
    }
  };

  return (
    <section className="assistant-workspace support-chat" aria-label="客服对话">
      <WorkspaceHeader title="智能客服" description="根据企业知识库回答问题，并保留对话记录。" />
      <div className="support-chat-messages" role="log" aria-live="polite" aria-busy={loading || busy}>
        {loading ? <Spin /> : messages.length === 0 && (
          <Empty className="support-chat-empty"
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="输入你的第一个问题"
          />
        )}
        {messages.map(item => (
          <article className={`support-chat-message support-chat-${item.role}`} key={item.id}>
            {item.role === 'user' ? item.content : <ReactMarkdown remarkPlugins={[remarkGfm]}>{item.content}</ReactMarkdown>}
            {item.metadata?.results?.length ? (
              <div className="chat-sources" aria-label="参考资料">
                {Array.from(new Set(item.metadata.results.map(source =>
                  source.page > 0 ? `${source.doc} · 第 ${source.page} 页` : source.doc
                ))).map(source => <Tag key={source}>{source}</Tag>)}
              </div>
            ) : null}
          </article>
        ))}
        {busy && <Typography.Text type="secondary"><Spin size="small" /> 正在查询资料</Typography.Text>}
        <div ref={bottom} />
      </div>
      <form className="support-chat-form" onSubmit={event => { event.preventDefault(); void send(); }}>
        <Input.TextArea
          aria-label="输入客服消息"
          placeholder="输入你的问题…"
          value={input}
          maxLength={2000}
          autoSize={{ minRows: 2, maxRows: 6 }}
          onChange={event => setInput(event.target.value)}
          onKeyDown={event => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              void send();
            }
          }}
        />
        <div className="support-chat-actions">
          <Button type="text" disabled={loading || busy} onClick={() => void send('联系人工客服')}>联系人工客服</Button>
          <Button type="primary" htmlType="submit" icon={<ArrowUpOutlined />} disabled={loading || busy || !input.trim()}>发送</Button>
        </div>
      </form>
    </section>
  );
}
