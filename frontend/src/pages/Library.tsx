import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, App, Button, Empty, List, Modal, Popconfirm, Select, Space, Tabs, Tag, Typography } from 'antd';
import { UploadOutlined } from '@ant-design/icons';

const API = process.env.REACT_APP_API_URL || 'http://localhost:8000';
const SCOPES = [
  { value: 'shared', label: '客服和直播共用' },
  { value: 'customer_service', label: '仅客服' },
  { value: 'live', label: '仅直播' },
];

type Kind = 'knowledge' | 'memory';

interface Entry {
  id: number;
  kind: Kind;
  title: string;
  content: string;
  scope: string;
  filename: string;
}

export default function Library({ token, openPdf }: { token: string; openPdf: () => void }) {
  const { message } = App.useApp();
  const [entries, setEntries] = useState<Entry[]>([]);
  const [kind, setKind] = useState<Kind>('knowledge');
  const [scope, setScope] = useState('shared');
  const [selected, setSelected] = useState<Entry>();
  const [file, setFile] = useState<File>();
  const fileInput = useRef<HTMLInputElement>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError('');
    try {
      const response = await fetch(`${API}/api/v1/library`, {
        headers: { Authorization: `Bearer ${token}` }, signal,
      });
      if (!response.ok) throw new Error();
      setEntries((await response.json()).entries);
    } catch {
      if (!signal?.aborted) setError('资料加载失败。');
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const resetFile = () => {
    setFile(undefined);
    if (fileInput.current) fileInput.current.value = '';
  };

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!file || saving) return;
    setSaving(true);
    try {
      const body = new FormData();
      body.set('file', file);
      body.set('kind', kind);
      body.set('scope', scope);
      const response = await fetch(`${API}/api/v1/library/import`, {
        method: 'POST', headers: { Authorization: `Bearer ${token}` }, body,
      });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : '导入失败，请检查文件。');
      message.success(`已导入 ${result.imported} 条，跳过 ${result.duplicates} 条重复资料`);
      resetFile();
      await load();
    } catch (failure) {
      message.error(failure instanceof Error ? failure.message : '导入失败。');
    } finally {
      setSaving(false);
    }
  };

  const remove = async (entry: Entry) => {
    try {
      const response = await fetch(`${API}/api/v1/library/${entry.id}`, {
        method: 'DELETE', headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok) throw new Error();
      setEntries(current => current.filter(item => item.id !== entry.id));
      message.success('资料已删除');
    } catch {
      message.error('无法删除资料，请刷新后重试。');
    }
  };

  return (
    <section className="assistant-workspace" aria-label="企业资料">
      <header className="assistant-workspace-heading">
        <div>
          <Typography.Title level={1}>企业资料</Typography.Title>
          <Typography.Paragraph type="secondary">导入业务资料，供智能客服和直播助手使用。</Typography.Paragraph>
        </div>
        <Button onClick={openPdf}>管理 PDF 知识库</Button>
      </header>
      <Tabs activeKey={kind} items={[{ key: 'knowledge', label: '知识库' }, { key: 'memory', label: '记忆库' }]}
        onChange={key => { setKind(key as Kind); resetFile(); }} />
      <form className="assistant-panel library-import" onSubmit={submit}>
        <Typography.Text>
          {kind === 'knowledge'
            ? '适合导入对外 FAQ、公开价格说明、服务细则和售后政策。'
            : '适合导入品牌称呼、回答偏好、活动背景和交接备注。请移除客户身份信息和私聊记录。'}
        </Typography.Text>
        <div className="library-import-fields">
          <label className="assistant-field">
            <span>文件</span>
            <input type="file" ref={fileInput} disabled={saving} onChange={event => setFile(event.target.files?.[0])}
              accept=".txt,.md,.json" aria-describedby="library-formats" />
          </label>
          <label className="assistant-field">
            <span>使用范围</span>
            <Select aria-label="使用范围" value={scope} options={SCOPES} onChange={setScope} disabled={saving} />
          </label>
          <Button htmlType="submit" type="primary" icon={<UploadOutlined />} disabled={!file} loading={saving}>导入</Button>
        </div>
        <Typography.Text type="secondary" id="library-formats">
          支持 UTF-8 的 TXT、Markdown 或 JSON。JSON 使用包含 title 和 content 的对象数组。
        </Typography.Text>
      </form>
      {error && <Alert type="error" showIcon message={error} action={<Button onClick={() => void load()} size="small">重试</Button>} />}
      <List className="library-entries" loading={loading} dataSource={entries.filter(entry => entry.kind === kind)}
        locale={{ emptyText: <Empty description="暂无导入资料" image={Empty.PRESENTED_IMAGE_SIMPLE} /> }}
        renderItem={entry => (
          <List.Item actions={[
            <Button key="view" type="link" onClick={() => setSelected(entry)}>查看</Button>,
            <Popconfirm key="delete" title={`删除「${entry.title}」？`} okText="删除" cancelText="取消" onConfirm={() => remove(entry)}>
              <Button type="link" danger>删除</Button>
            </Popconfirm>,
          ]}>
            <List.Item.Meta title={entry.title} description={(
              <Space wrap><Tag>{SCOPES.find(option => option.value === entry.scope)?.label}</Tag>{entry.filename}</Space>
            )} />
          </List.Item>
        )} />
      <Modal title={selected?.title} open={!!selected}
        footer={<Button onClick={() => setSelected(undefined)}>关闭资料</Button>}
        onCancel={() => setSelected(undefined)}>
        <div className="library-content">{selected?.content}</div>
      </Modal>
    </section>
  );
}
