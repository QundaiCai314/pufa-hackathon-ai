import React, { useCallback, useEffect, useState } from 'react';
import { Alert, App, Button, Drawer, Dropdown, Empty, Input, Select, Space, Table, Tabs, Tag } from 'antd';
import {
  ArrowDownOutlined, ArrowUpOutlined, AuditOutlined, DownOutlined, PlusOutlined, ReloadOutlined, SearchOutlined,
} from '@ant-design/icons';
import WorkspaceHeader from '../WorkspaceHeader';
import { Operation, operations, OrderForm, Product, ProductForm, RequestInventory } from './InventoryForms';

const API = process.env.REACT_APP_API_URL || 'http://localhost:8000';
const tools: { kind: Operation; icon: React.ReactNode; text: string }[] = [
  { kind: 'inbound', icon: <ArrowDownOutlined />, text: '采购到货、退货回库、期初登记' },
  { kind: 'outbound', icon: <ArrowUpOutlined />, text: '销售发货、领用、采购退货和报损' },
  { kind: 'count', icon: <AuditOutlined />, text: '录入实盘数量，核对账面差异' },
];
const stockStatus = (product: Product) => product.stock === 0 ? 'empty' :
  product.stock <= product.min_stock ? 'low' : 'ok';
const states = {
  empty: { label: '缺货', color: 'error' },
  low: { label: '待补货', color: 'warning' },
  ok: { label: '正常', color: 'success' },
};

interface Movement {
  product_id: string;
  sku: string;
  name: string;
  delta: number;
  stock_after: number;
  unit: string;
}

interface Order {
  id: string;
  kind: Operation;
  reason: string;
  reference: string;
  note: string;
  operator: string;
  created_at: string;
  lines: Movement[];
}

interface OrderList { orders: Order[]; has_more: boolean }
type Editor = { type: 'product'; product?: Product } | { type: 'order'; kind: Operation; product?: Product };
const documentNumber = (order: Order) => `${operations[order.kind].prefix}-${order.id.slice(0, 8).toUpperCase()}`;
const displayTime = (value: string) => new Date(/(?:Z|[+-]\d{2}:\d{2})$/.test(value) ? value : value + 'Z')
  .toLocaleString('zh-CN', { hour12: false });

export default function Inventory({ token }: { token: string }) {
  const { message } = App.useApp();
  const [products, setProducts] = useState<Product[]>([]);
  const [journal, setJournal] = useState<OrderList>({ orders: [], has_more: false });
  const [tab, setTab] = useState('catalog');
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('all');
  const [kind, setKind] = useState<Operation>();
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [journalLoading, setJournalLoading] = useState(false);
  const [catalogError, setCatalogError] = useState('');
  const [journalError, setJournalError] = useState('');
  const [editor, setEditor] = useState<Editor>();
  const [viewed, setViewed] = useState<Order>();

  const request: RequestInventory = useCallback(async <T,>(path: string, options?: RequestInit) => {
    const response = await fetch(`${API}/api/v1/inventory${path}`, {
      ...options,
      headers: { Authorization: `Bearer ${token}`, ...(options?.body ? { 'Content-Type': 'application/json' } : {}) },
    });
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '请求失败，请重试。');
    return data as T;
  }, [token]);

  const refresh = () => setRevision(value => value + 1);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setCatalogError('');
    request<{ products: Product[] }>('/products', { signal: controller.signal })
      .then(data => setProducts(data.products))
      .catch(() => { if (!controller.signal.aborted) setCatalogError('商品台账加载失败。'); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [request, revision]);

  useEffect(() => {
    if (tab !== 'ledger') return;
    const controller = new AbortController();
    setJournalLoading(true);
    setJournalError('');
    request<OrderList>(`/orders?page=${page}${kind ? `&kind=${kind}` : ''}`, { signal: controller.signal })
      .then(data => setJournal(data))
      .catch(() => { if (!controller.signal.aborted) setJournalError('库存流水加载失败。'); })
      .finally(() => { if (!controller.signal.aborted) setJournalLoading(false); });
    return () => controller.abort();
  }, [tab, page, kind, request, revision]);

  const counts = products.reduce((items, product) => {
    items[stockStatus(product)]++;
    return items;
  }, { ok: 0, low: 0, empty: 0 });
  const normalized = query.trim().toLowerCase();
  const filtered = products.filter(product =>
    (status === 'all' || stockStatus(product) === status) &&
    [product.name, product.sku, product.category].some(value => value.toLowerCase().includes(normalized))
  );
  const setStockFilter = (value: string) => { setTab('catalog'); setStatus(value); };
  const saved = () => {
    if (editor?.type === 'order') {
      setPage(1);
      setKind(undefined);
      setTab('ledger');
      message.success('单据已入账');
    } else {
      message.success('商品已保存');
    }
    setEditor(undefined);
    refresh();
  };
  const editModal = { request, saved, close: () => setEditor(undefined) };

  return (
    <section className="assistant-workspace inventory-workspace">
      <WorkspaceHeader title="库存管理" description="维护商品、登记出入库，核对库存和业务流水。"
        action={<Space wrap>
          <Button icon={<ReloadOutlined />} onClick={refresh} loading={loading || journalLoading}>刷新</Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setEditor({ type: 'product' })}>新增商品</Button>
        </Space>} />
      {catalogError && <Alert type="error" showIcon message={catalogError} />}
      <div className="inventory-metrics">
        {[
          { key: 'all', label: '商品总数', value: products.length },
          { key: 'ok', label: '库存正常', value: counts.ok },
          { key: 'low', label: '待补货', value: counts.low },
          { key: 'empty', label: '缺货', value: counts.empty },
        ].map(item => <button key={item.key} type="button" className="assistant-panel inventory-metric"
          aria-pressed={status === item.key && tab === 'catalog'} onClick={() => setStockFilter(item.key)}>
          <span>{item.label}</span><strong>{loading && !products.length ? '—' : item.value}</strong>
        </button>)}
      </div>
      <div className="inventory-tools">
        {tools.map(tool => <button key={tool.kind} type="button" className="workspace-tile" disabled={!products.length}
          onClick={() => setEditor({ type: 'order', kind: tool.kind })}>
          <span className="workspace-tile-icon" aria-hidden="true">{tool.icon}</span>
          <span className="workspace-tile-copy"><strong>新建{operations[tool.kind].label}单</strong><span>{tool.text}</span></span>
        </button>)}
      </div>
      <div className="assistant-panel inventory-table-panel">
        <Tabs activeKey={tab} onChange={setTab} items={[
          { key: 'catalog', label: '库存台账', children: <>
            <div className="inventory-filters">
              <Input allowClear prefix={<SearchOutlined />} aria-label="搜索商品" placeholder="搜索商品名称、编码或分类"
                value={query} onChange={event => setQuery(event.target.value)} />
              <Select aria-label="库存状态" value={status} onChange={setStatus}
                options={[{ value: 'all', label: '全部库存状态' }, ...Object.entries(states).map(([value, item]) => ({ value, label: item.label }))]} />
            </div>
            <Table<Product> rowKey="id" size="middle" scroll={{ x: 760 }} loading={loading} dataSource={filtered}
              pagination={{ pageSize: 10, showSizeChanger: false }}
              locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={products.length ? '没有匹配的商品' : '暂无商品，新增商品后即可开单'} /> }}
              columns={[
                { title: '商品', dataIndex: 'name', render: (name, product) => <div className="inventory-product-name"><strong>{name}</strong><span>{product.sku}</span></div> },
                { title: '分类', dataIndex: 'category', render: value => value || '—' },
                { title: '可用库存', align: 'right', render: (_, product) => <strong>{product.stock} {product.unit}</strong> },
                { title: '预警线', dataIndex: 'min_stock', align: 'right' },
                { title: '状态', render: (_, product) => { const item = states[stockStatus(product)]; return <Tag color={item.color}>{item.label}</Tag>; } },
                { title: '操作', render: (_, product) => <Dropdown menu={{
                  items: [{ key: 'edit', label: '编辑商品' }, ...tools.map(tool => ({ key: tool.kind, label: operations[tool.kind].label }))],
                  onClick: ({ key }) => setEditor(key === 'edit' ? { type: 'product', product } : { type: 'order', kind: key as Operation, product }),
                }}>
                  <Button size="small" type="text" aria-label={`${product.name}操作`}>操作 <DownOutlined /></Button>
                </Dropdown> },
              ]} />
          </> },
          { key: 'ledger', label: '库存流水', children: <>
            <div className="inventory-filters">
              <Select aria-label="单据类型" value={kind || 'all'} onChange={value => { setKind(value === 'all' ? undefined : value as Operation); setPage(1); }}
                options={[{ value: 'all', label: '全部单据类型' }, ...tools.map(tool => ({ value: tool.kind, label: operations[tool.kind].label }))]} />
            </div>
            {journalError && <Alert type="error" showIcon message={journalError} className="workspace-inline-alert" />}
            <Table<Order> rowKey="id" scroll={{ x: 780 }} loading={journalLoading} dataSource={journal.orders} pagination={false}
              locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无库存流水" /> }}
              columns={[
                { title: '单据号', dataIndex: 'id', render: (_, order) => <strong>{documentNumber(order)}</strong> },
                { title: '业务类型', dataIndex: 'reason' },
                { title: '关联单号', dataIndex: 'reference', render: value => value || '—' },
                { title: '商品种数', render: (_, order) => order.lines.length },
                { title: '操作人', dataIndex: 'operator' },
                { title: '入账时间', dataIndex: 'created_at', render: displayTime },
                { title: '详情', render: (_, order) => <Button size="small" type="link" onClick={() => setViewed(order)}>查看明细</Button> },
              ]} />
            <div className="inventory-pager">
              <Button size="small" disabled={page <= 1 || journalLoading} onClick={() => setPage(value => value - 1)}>上一页</Button>
              <span>第 {page} 页</span>
              <Button size="small" disabled={!journal.has_more || journalLoading} onClick={() => setPage(value => value + 1)}>下一页</Button>
            </div>
          </> },
        ]} />
      </div>

      {editor?.type === 'product' && <ProductForm product={editor.product} {...editModal} />}
      {editor?.type === 'order' && <OrderForm kind={editor.kind} products={products} initialProduct={editor.product?.id} {...editModal} />}
      <Drawer open={Boolean(viewed)} title={viewed ? documentNumber(viewed) : '库存单据'} width="min(580px, 100%)" onClose={() => setViewed(undefined)}>
        {viewed && <>
          <p>{viewed.reason} · {viewed.operator} · {displayTime(viewed.created_at)}</p>
          {viewed.reference && <p>关联单号 {viewed.reference}</p>}
          {viewed.note && <p>备注 {viewed.note}</p>}
          <Table<Movement> rowKey="product_id" size="small" pagination={false} dataSource={viewed.lines}
            columns={[
              { title: '商品', render: (_, item) => <div className="inventory-product-name"><strong>{item.name}</strong><span>{item.sku}</span></div> },
              { title: '变动', align: 'right', render: (_, item) => `${item.delta > 0 ? '+' : ''}${item.delta} ${item.unit}` },
              { title: '入账后库存', align: 'right', render: (_, item) => `${item.stock_after} ${item.unit}` },
            ]} />
        </>}
      </Drawer>
    </section>
  );
}
