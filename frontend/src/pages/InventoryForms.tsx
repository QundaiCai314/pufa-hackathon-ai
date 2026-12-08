import React, { useState } from 'react';
import { Alert, Button, Form, Input, InputNumber, Modal, Select } from 'antd';
import { DeleteOutlined, PlusOutlined } from '@ant-design/icons';

export type Operation = 'inbound' | 'outbound' | 'count';
export type RequestInventory = <T>(path: string, options?: RequestInit) => Promise<T>;

export interface Product {
  id: string;
  sku: string;
  name: string;
  category: string;
  unit: string;
  min_stock: number;
  stock: number;
}

export const operations = {
  inbound: { label: '入库', prefix: 'IN', reasons: ['采购入库', '客户退货', '期初库存', '其他入库'] },
  outbound: { label: '出库', prefix: 'OUT', reasons: ['销售出库', '领用出库', '退回供应商', '报损出库', '其他出库'] },
  count: { label: '盘点', prefix: 'CK', reasons: ['实物盘点'] },
};

const MAX_STOCK = 1000000;
const getError = (failure: unknown) => failure instanceof Error ? failure.message : '操作失败，请重试。';
const makeId = () => {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
};

interface CommonProps {
  request: RequestInventory;
  close: () => void;
  saved: () => void;
}

export function ProductForm({ product, request, close, saved }: CommonProps & { product?: Product }) {
  const [form] = Form.useForm();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submit = async (values: Partial<Product>) => {
    setBusy(true);
    setError('');
    try {
      await request(product ? `/products/${product.id}` : '/products', {
        method: product ? 'PUT' : 'POST', body: JSON.stringify(values),
      });
      saved();
    } catch (failure) { setError(getError(failure)); }
    finally { setBusy(false); }
  };
  return (
    <Modal open title={product ? '编辑商品' : '新增商品'} onCancel={close} onOk={() => form.submit()}
      okText="保存商品" cancelText="取消" confirmLoading={busy} cancelButtonProps={{ disabled: busy }}
      closable={!busy} maskClosable={!busy} keyboard={!busy}>
      <Form form={form} layout="vertical" initialValues={product || { unit: '件', min_stock: 0 }} disabled={busy} onFinish={submit}>
        {error && <Alert className="workspace-inline-alert" showIcon type="error" message={error} />}
        {product && <p className="inventory-fixed-fields">{product.sku} · 单位 {product.unit}</p>}
        {!product && <Form.Item label="商品编码" name="sku" rules={[{ required: true, whitespace: true }]}>
          <Input maxLength={60} placeholder="如 FILTER-001" />
        </Form.Item>}
        <Form.Item label="商品名称" name="name" rules={[{ required: true, whitespace: true }]}>
          <Input maxLength={120} placeholder="如机油滤芯" />
        </Form.Item>
        <div className="inventory-form-grid">
          <Form.Item label="分类" name="category"><Input maxLength={60} placeholder="如配件、耗材" /></Form.Item>
          {!product && <Form.Item label="单位" name="unit" rules={[{ required: true, whitespace: true }]}>
            <Input maxLength={16} placeholder="如件、盒、瓶" />
          </Form.Item>}
          <Form.Item label="库存预警线" name="min_stock" rules={[{ required: true }]}>
            <InputNumber min={0} max={MAX_STOCK} precision={0} />
          </Form.Item>
        </div>
      </Form>
    </Modal>
  );
}

interface LineInput { product_id?: string; quantity?: number }
interface OrderInput { reason: string; reference?: string; note?: string; lines: LineInput[] }

export function OrderForm({ kind, products, initialProduct, request, close, saved }: CommonProps & {
  kind: Operation; products: Product[]; initialProduct?: string;
}) {
  const [form] = Form.useForm<OrderInput>();
  const [orderId] = useState(makeId);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const chosen = Form.useWatch('lines', form);
  const options = products.map(product => ({ value: product.id, label: `${product.sku} · ${product.name}` }));
  const count = kind === 'count';
  const submit = async (values: OrderInput) => {
    setBusy(true);
    setError('');
    try {
      await request('/orders', {
        method: 'POST',
        body: JSON.stringify({
          ...values, id: orderId, kind,
          lines: values.lines.map(item => count ? {
            ...item, expected_stock: products.find(product => product.id === item.product_id)?.stock,
          } : item),
        }),
      });
      saved();
    } catch (failure) { setError(getError(failure)); }
    finally { setBusy(false); }
  };
  return (
    <Modal open width={720} title={`新建${operations[kind].label}单`} onCancel={close}
      onOk={() => form.submit()} okText="确认入账" cancelText="取消" confirmLoading={busy}
      cancelButtonProps={{ disabled: busy }} closable={!busy} maskClosable={!busy} keyboard={!busy}>
      <Form form={form} layout="vertical" disabled={busy} onFinish={submit}
        initialValues={{ reason: operations[kind].reasons[0], lines: [{ product_id: initialProduct }] }}>
        {error && <Alert className="workspace-inline-alert" showIcon type="error" message={error} />}
        <div className="inventory-form-grid">
          <Form.Item label="业务类型" name="reason" rules={[{ required: true }]}>
            <Select options={operations[kind].reasons.map(reason => ({ value: reason, label: reason }))} />
          </Form.Item>
          <Form.Item label="关联单号" name="reference"><Input maxLength={80} placeholder="可填采购单、订单或工单编号" /></Form.Item>
        </div>
        <Form.List name="lines">
          {(fields, { add, remove }) => <>
            {fields.map(({ key, name }, index) => {
              const product = products.find(item => item.id === chosen?.[index]?.product_id);
              return (
                <div className="inventory-order-line" key={key}>
                  <Form.Item name={[name, 'product_id']} label={`商品 ${index + 1}`} rules={[{ required: true }]}
                    extra={product ? `当前库存 ${product.stock} ${product.unit}` : undefined}>
                    <Select showSearch optionFilterProp="label" options={options.map(option => ({
                      ...option, disabled: chosen?.some((item, at) => at !== index && item?.product_id === option.value),
                    }))} placeholder="搜索商品名称或编码" />
                  </Form.Item>
                  <Form.Item name={[name, 'quantity']} label={count ? '实盘数量' : '数量'} rules={[{ required: true }]}>
                    <InputNumber aria-label={`第 ${index + 1} 项${count ? '实盘数量' : '数量'}`}
                      precision={0} min={count ? 0 : 1} max={MAX_STOCK} />
                  </Form.Item>
                  <Button className="inventory-line-remove" type="text" size="small" icon={<DeleteOutlined />}
                    disabled={fields.length === 1 || busy} aria-label={`移除商品 ${index + 1}`} onClick={() => remove(name)} />
                </div>
              );
            })}
            <Button icon={<PlusOutlined />} disabled={fields.length >= Math.min(products.length, 30)} onClick={() => add()}>添加商品明细</Button>
          </>}
        </Form.List>
        <Form.Item className="inventory-note" name="note" label="备注"><Input.TextArea rows={2} maxLength={240} /></Form.Item>
      </Form>
    </Modal>
  );
}
