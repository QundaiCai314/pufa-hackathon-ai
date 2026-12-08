import React, { useState } from 'react';
import { Button, Input } from 'antd';
import {
  AimOutlined, ArrowRightOutlined, ClockCircleOutlined, CustomerServiceOutlined,
  FileTextOutlined, MessageOutlined, VideoCameraOutlined,
} from '@ant-design/icons';

interface Props {
  isAdmin: boolean;
  onStartChat: (preset?: string) => void;
  onOpenDocs: () => void;
  onOpenLive: () => void;
}

const suggestions = [
  { icon: <ClockCircleOutlined />, label: '营业时间', prompt: '周末几点营业？' },
  { icon: <AimOutlined />, label: '配送方式', prompt: '支持哪些配送方式？' },
  { icon: <FileTextOutlined />, label: '售后政策', prompt: '退换货政策是什么？' },
  { icon: <CustomerServiceOutlined />, label: '人工客服', prompt: '联系人工客服' },
];

export default function Home({ isAdmin, onStartChat, onOpenDocs, onOpenLive }: Props) {
  const [query, setQuery] = useState('');

  return (
    <section className="assistant-workspace home-workspace" aria-label="工作台">
      <div className="home-hero">
        <div className="hero-icon" aria-hidden="true"><MessageOutlined /></div>
        <h1>有什么可以帮你？</h1>
        <p>从企业资料里查找产品、营业信息和售后政策。</p>
        <form className="home-query" onSubmit={event => { event.preventDefault(); onStartChat(query.trim() || undefined); }}>
          <Input
            aria-label="你的问题" placeholder="输入一个问题…" value={query}
            onChange={event => setQuery(event.target.value)} maxLength={2000}
          />
          <Button type="primary" htmlType="submit" icon={<ArrowRightOutlined />}>开始问答</Button>
        </form>
      </div>
      <section className="home-section">
        <h2>常见问题</h2>
        <div className="home-suggestions">
          {suggestions.map(item => (
            <button key={item.label} className="workspace-tile" type="button" onClick={() => onStartChat(item.prompt)}>
              <span className="workspace-tile-icon" aria-hidden="true">{item.icon}</span>
              <span className="workspace-tile-copy"><strong>{item.label}</strong><span>{item.prompt}</span></span>
            </button>
          ))}
        </div>
      </section>
      {isAdmin && <section className="home-section">
        <h2>运营工具</h2>
        <div className="home-tools">
          <button className="workspace-tile" type="button" onClick={onOpenDocs}>
            <span className="workspace-tile-icon" aria-hidden="true"><FileTextOutlined /></span>
            <span className="workspace-tile-copy"><strong>企业资料</strong><span>维护客服和直播共用的知识与记忆</span></span>
            <ArrowRightOutlined aria-hidden="true" />
          </button>
          <button className="workspace-tile" type="button" onClick={onOpenLive}>
            <span className="workspace-tile-icon" aria-hidden="true"><VideoCameraOutlined /></span>
            <span className="workspace-tile-copy"><strong>直播助手</strong><span>生成口播稿，控制播报和字幕</span></span>
            <ArrowRightOutlined aria-hidden="true" />
          </button>
        </div>
      </section>}
    </section>
  );
}
