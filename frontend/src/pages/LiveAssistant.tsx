import React, { useEffect, useRef, useState } from 'react';
import { Alert, App, Button, Input, Space, Tag, Typography } from 'antd';
import { AudioOutlined, CopyOutlined, ExportOutlined, StopOutlined } from '@ant-design/icons';

const API = process.env.REACT_APP_API_URL || 'http://localhost:8000';

interface Caption {
  text: string;
  brand: string;
}

interface Draft {
  answer: string;
  sources: { doc: string; page: number }[];
  handoff: boolean;
}

function CaptionScreen({ caption }: { caption: Caption }) {
  return (
    <div className="live-caption" aria-live="polite">
      <div className="live-caption-header"><span>{caption.brand}</span><span>AI 助播</span></div>
      <div className="live-caption-text">{caption.text}</div>
    </div>
  );
}

export function LiveStage({ stageId }: { stageId: string }) {
  const [caption, setCaption] = useState<Caption>({ text: '', brand: '' });

  useEffect(() => {
    if (!('BroadcastChannel' in window)) return;
    const channel = new BroadcastChannel(`live-assistant.${stageId}`);
    channel.onmessage = ({ data }) => {
      if (data?.type === 'caption' && typeof data.caption?.text === 'string' && typeof data.caption?.brand === 'string') {
        setCaption(data.caption);
      }
    };
    channel.postMessage({ type: 'connect' });
    return () => channel.close();
  }, [stageId]);

  return <main className="live-stage"><CaptionScreen caption={caption} /></main>;
}

export default function LiveAssistant({ token, brand }: { token: string; brand: string }) {
  const { message } = App.useApp();
  const [question, setQuestion] = useState('');
  const [result, setResult] = useState<Draft>();
  const [draft, setDraft] = useState('');
  const [loading, setLoading] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [caption, setCaption] = useState<Caption>({ text: '', brand });
  const [stageId] = useState(() => Array.from(crypto.getRandomValues(new Uint32Array(4)), part => part.toString(16).padStart(8, '0')).join(''));
  const channel = useRef<BroadcastChannel>();
  const captionRef = useRef(caption);
  const utterance = useRef<SpeechSynthesisUtterance>();
  const pending = useRef<AbortController>();
  const canSpeak = 'speechSynthesis' in window && 'SpeechSynthesisUtterance' in window;
  const canStage = 'BroadcastChannel' in window;

  useEffect(() => {
    if (canStage) {
      const connection = new BroadcastChannel(`live-assistant.${stageId}`);
      channel.current = connection;
      connection.onmessage = ({ data }) => {
        if (data?.type === 'connect') connection.postMessage({ type: 'caption', caption: captionRef.current });
      };
    }
    return () => {
      channel.current?.postMessage({ type: 'caption', caption: { ...captionRef.current, text: '' } });
      channel.current?.close();
      channel.current = undefined;
      pending.current?.abort();
      if (utterance.current) {
        utterance.current = undefined;
        window.speechSynthesis.cancel();
      }
    };
  }, [canStage, stageId]);

  const publishCaption = (text: string) => {
    const next = { text, brand };
    captionRef.current = next;
    setCaption(next);
    channel.current?.postMessage({ type: 'caption', caption: next });
  };

  const generate = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!question.trim() || loading) return;
    const controller = new AbortController();
    pending.current = controller;
    setLoading(true);
    setDraft('');
    setResult(undefined);
    try {
      const response = await fetch(`${API}/api/v1/live/draft`, {
        method: 'POST', signal: controller.signal,
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: question.trim() }),
      });
      if (!response.ok) throw new Error();
      const data: Draft = await response.json();
      setResult(data);
      setDraft(data.answer);
    } catch {
      if (!controller.signal.aborted) message.error('无法生成草稿，请重试。');
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  };

  const stop = () => {
    const active = utterance.current;
    utterance.current = undefined;
    if (active) window.speechSynthesis.cancel();
    setSpeaking(false);
    publishCaption('');
  };

  const speak = () => {
    if (!draft.trim() || !canSpeak || speaking) return;
    const text = draft.trim();
    const item = new SpeechSynthesisUtterance(text);
    item.lang = 'zh-CN';
    const voice = window.speechSynthesis.getVoices().find(option => option.lang.toLowerCase() === 'zh-cn');
    if (voice) item.voice = voice;
    item.onstart = () => { if (utterance.current === item) publishCaption(text); };
    item.onend = () => {
      if (utterance.current !== item) return;
      utterance.current = undefined;
      stop();
    };
    item.onerror = () => {
      if (utterance.current !== item) return;
      stop();
      message.error('浏览器无法播放语音，请检查中文语音和音频输出。');
    };
    utterance.current = item;
    setSpeaking(true);
    window.speechSynthesis.speak(item);
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(draft.trim());
      message.success('已复制口播稿');
    } catch {
      message.error('无法访问剪贴板，请选中口播稿手动复制。');
    }
  };

  const stageUrl = new URL(window.location.href);
  stageUrl.searchParams.set('live-stage', stageId);
  return (
    <section className="assistant-workspace" aria-label="直播助手">
      <header className="assistant-workspace-heading">
        <div>
          <Typography.Title level={1}>直播助手</Typography.Title>
          <Typography.Paragraph type="secondary">输入公屏问题，生成并确认口播稿，再播放语音或推送字幕。</Typography.Paragraph>
        </div>
        {canStage && <Button href={stageUrl.toString()} target="_blank" rel="noopener noreferrer" icon={<ExportOutlined />}>打开字幕窗口</Button>}
      </header>
      <div className="live-workspace-grid">
        <div className="assistant-panel live-controls">
          <form onSubmit={generate} className="live-controls">
            <label className="assistant-field" htmlFor="live-question">观众问题</label>
            <Input.TextArea id="live-question" value={question} maxLength={1000} rows={3} placeholder="例如：周末营业到几点？"
              onChange={event => setQuestion(event.target.value)} />
            <Button htmlType="submit" type="primary" loading={loading} disabled={!question.trim()}>生成口播稿</Button>
          </form>
          <label className="assistant-field" htmlFor="live-draft">口播稿</label>
          <Input.TextArea id="live-draft" value={draft} onChange={event => setDraft(event.target.value)}
            rows={6} disabled={loading} maxLength={1000} placeholder="生成后也可以手动编辑" />
          {result?.handoff && <Alert type="warning" showIcon message="资料不足或需要人工确认，请核对后再播报。" />}
          {!canSpeak && <Alert type="info" message="此浏览器不支持语音播放。可以复制口播稿或单独显示字幕。" />}
          {result?.sources.length ? <Space size={[4, 4]} wrap>
            {result.sources.map((source, index) => <Tag key={index}>{source.doc}{source.page > 0 && ` · 第 ${source.page} 页`}</Tag>)}
          </Space> : null}
          <Space wrap>
            <Button type="primary" icon={<AudioOutlined />} disabled={!draft.trim() || speaking || !canSpeak} onClick={speak}>播报</Button>
            <Button icon={<StopOutlined />} disabled={!speaking && !caption.text} onClick={stop}>停止并清除字幕</Button>
            <Button disabled={!draft.trim() || speaking} onClick={() => publishCaption(draft.trim())}>仅显示字幕</Button>
            <Button icon={<CopyOutlined />} disabled={!draft.trim()} onClick={() => void copy()}>复制</Button>
          </Space>
        </div>
        <div className="live-preview">
          <Typography.Title level={2}>字幕预览</Typography.Title>
          <CaptionScreen caption={caption} />
          <Typography.Paragraph type="secondary">用直播伴侣或 OBS 采集独立字幕窗口，运营台上的问题和草稿留在本机。</Typography.Paragraph>
        </div>
      </div>
    </section>
  );
}
