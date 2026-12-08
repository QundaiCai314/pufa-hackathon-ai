import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Empty, Space, Table, Tag } from 'antd';

const API = process.env.REACT_APP_API_URL || 'http://localhost:8000';
const STATUS: Record<string, string> = {
  queued: '待处理',
  preview: '草稿已生成',
  sending: '发送中或待确认',
  sent: '已发送',
  failed: '发送待核对',
  expired: '已过期',
};

interface Message {
  id: number;
  received_at: string;
  question: string;
  reply: string | null;
  status: string;
  handoff: boolean;
  failure: string | null;
}

interface Inbox {
  enabled: boolean;
  mode?: string;
  messages: Message[];
}

export default function DouyinMessages({ token }: { token: string }) {
  const [inbox, setInbox] = useState<Inbox>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(false);
    try {
      const response = await fetch(`${API}/api/v1/channels/douyin/messages`, {
        headers: { Authorization: `Bearer ${token}` },
        signal,
      });
      if (!response.ok) throw new Error();
      setInbox(await response.json());
    } catch {
      if (!signal?.aborted) setError(true);
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    return () => controller.abort();
  }, [refresh]);

  return (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      <Button onClick={() => void refresh()} loading={loading}>刷新私信</Button>
      {error && <Alert type="error" showIcon message="无法加载抖音私信，请刷新重试。" />}
      {inbox?.enabled === false && <Alert showIcon message="抖音私信渠道尚未启用。" />}
      {inbox?.enabled && (
        <Alert
          showIcon
          type={inbox.mode === 'live' ? 'success' : 'info'}
          message={inbox.mode === 'live' ? '已配置自动发送' : '预览模式 · 回复只保存在这里'}
        />
      )}
      <Table<Message>
        rowKey="id"
        loading={loading}
        dataSource={inbox?.messages ?? []}
        scroll={{ x: 680 }}
        locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无私信记录" /> }}
        columns={[
          { title: '接收时间', dataIndex: 'received_at', width: 165, render: (time: string) => new Date(time.replace(' ', 'T') + 'Z').toLocaleString() },
          { title: '用户消息', dataIndex: 'question' },
          { title: '客服回复', dataIndex: 'reply', render: (reply: string | null) => reply || '—' },
          {
            title: '状态',
            width: 170,
            render: (_, row) => (
              <Space direction="vertical" size={2}>
                <Tag color={row.status === 'failed' ? 'error' : row.status === 'sent' ? 'success' : 'default'}>
                  {STATUS[row.status] || row.status}
                </Tag>
                {row.handoff ? <Tag color="warning">建议人工跟进</Tag> : null}
                {row.failure}
              </Space>
            ),
          },
        ]}
      />
    </Space>
  );
}
