import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Descriptions, Empty, Skeleton, Space, Table, Tag } from 'antd';
import { DatabaseOutlined, ExportOutlined, InboxOutlined, ReloadOutlined } from '@ant-design/icons';
import WorkspaceHeader from '../WorkspaceHeader';

const API = process.env.REACT_APP_API_URL || 'http://localhost:8000';
const ADMINER_URL = process.env.REACT_APP_ADMINER_URL || 'http://localhost:8080';
const statusLabels = {
  ready: '可用', empty: '等待数据', unavailable: '连接异常', disabled: '未启用',
};
type StoreStatus = keyof typeof statusLabels;
type Counts = { status: StoreStatus; counts: Record<string, number> };
type TableRow = { name: string; rows: number; bytes: number };
interface Overview {
  demo?: boolean;
  postgres: { status: StoreStatus; tables: TableRow[] };
  qdrant: { status: StoreStatus; collection: string | null };
  library: Counts;
  douyin: Counts;
}

function StoreCard({ title, status, description, children }: {
  title: string; status: StoreStatus; description: string; children?: React.ReactNode;
}) {
  return (
    <article className="assistant-panel database-card">
      <div className="database-card-heading">
        <span className="workspace-tile-icon" aria-hidden="true"><DatabaseOutlined /></span>
        <h2>{title}</h2>
        <Tag color={status === 'ready' ? 'success' : status === 'unavailable' ? 'error' : 'default'}>{statusLabels[status]}</Tag>
      </div>
      <p>{description}</p>
      {children}
    </article>
  );
}

function sizeLabel(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
}

export default function Databases({ token, openLibrary, openInventory }: {
  token: string; openLibrary: () => void; openInventory: () => void;
}) {
  const [overview, setOverview] = useState<Overview>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(false);
    try {
      const response = await fetch(`${API}/api/v1/admin/databases`, { headers: { Authorization: `Bearer ${token}` }, signal });
      if (!response.ok) throw new Error();
      setOverview(await response.json());
    } catch {
      if (!signal?.aborted) setError(true);
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  return (
    <section className="assistant-workspace">
      <WorkspaceHeader title="数据库管理" description="检查业务数据、知识索引和私信队列的状态。"
        action={<Space wrap>
          <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void load()}>刷新状态</Button>
          <Button type="primary" icon={<InboxOutlined />} onClick={openInventory}>打开库存管理</Button>
        </Space>} />
      {error && <Alert type="error" showIcon message="无法加载数据库概览，请刷新重试。" />}
      {!overview && loading && <div className="assistant-panel"><Skeleton active /></div>}
      {overview && <>
        {overview.demo && <Alert showIcon message="本地试用正在使用样例数据。" className="workspace-inline-alert" />}
        <div className="database-grid">
          <StoreCard title="PostgreSQL" status={overview.postgres.status} description="保存账号、客户会话、库存台账和业务单据。">
            {overview.postgres.status === 'ready' && <Table<TableRow> rowKey="name" size="small" pagination={false}
              scroll={{ x: 320 }} dataSource={overview.postgres.tables}
              locale={{ emptyText: <Empty description="暂无业务表" image={Empty.PRESENTED_IMAGE_SIMPLE} /> }}
              columns={[
                { title: '数据表', dataIndex: 'name' },
                { title: '估算行数', dataIndex: 'rows', align: 'right' },
                { title: '占用空间', dataIndex: 'bytes', align: 'right', render: sizeLabel },
              ]} />}
          </StoreCard>
          <StoreCard title="Qdrant" status={overview.qdrant.status} description="保存 PDF 文档的向量索引。">
            <Descriptions size="small" column={1} items={[{
              key: 'collection', label: '集合', children: overview.qdrant.collection || '—',
            }]} />
          </StoreCard>
          <StoreCard title="知识与记忆" status={overview.library.status} description="SQLite 保存导入的知识和业务记忆。">
            <Descriptions size="small" column={1} items={[
              { key: 'knowledge', label: '知识条目', children: overview.library.counts.knowledge ?? 0 },
              { key: 'memory', label: '记忆条目', children: overview.library.counts.memory ?? 0 },
            ]} />
            <Button onClick={openLibrary}>管理企业资料</Button>
          </StoreCard>
          <StoreCard title="抖音私信队列" status={overview.douyin.status} description="SQLite 保存待处理消息、草稿和发送状态。">
            <Descriptions size="small" column={1} items={[
              { key: 'queued', label: '待处理', children: overview.douyin.counts.queued ?? 0 },
              { key: 'preview', label: '草稿', children: overview.douyin.counts.preview ?? 0 },
              { key: 'failed', label: '发送待核对', children: (overview.douyin.counts.failed ?? 0) + (overview.douyin.counts.sending ?? 0) },
            ]} />
          </StoreCard>
        </div>
        {!overview.demo && <section className="assistant-panel database-connect">
          <h2>管理 PostgreSQL</h2>
          <p>在部署主机启动开源控制台，再用数据库账号登录 Adminer。</p>
          <code>docker compose --profile db-tools up -d adminer</code>
          <Button href={ADMINER_URL} target="_blank" rel="noopener noreferrer" icon={<ExportOutlined />}>打开 Adminer</Button>
        </section>}
      </>}
    </section>
  );
}
