import React, { useState } from 'react';
import { Alert, App as AntApp, Button, Input, Radio, Tabs } from 'antd';
import { MessageOutlined } from '@ant-design/icons';

const API = process.env.REACT_APP_API_URL || 'http://localhost:8000';

export default function Login({ brandName, onLogin }: { brandName: string; onLogin: (data: any) => void }) {
  const { message } = AntApp.useApp();
  const [register, setRegister] = useState(false);
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [userType, setUserType] = useState('customer');
  const [adminCode, setAdminCode] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (loading) return;
    setError('');
    setLoading(true);
    try {
      const body = register
        ? { username, email, password, user_type: userType, admin_code: userType === 'admin' ? adminCode : undefined }
        : { username, password };
      const response = await fetch(`${API}/api/v1/auth/${register ? 'register' : 'login'}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '操作失败');
      onLogin(data);
      message.success(register ? '注册并登录成功' : '登录成功');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : '操作失败');
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="support-login">
      <div className="support-login-card">
        <section className="support-login-brand">
          <div className="workspace-brand"><span className="brand-mark" aria-hidden="true"><MessageOutlined /></span>{brandName}</div>
          <h1>企业 AI 工作台</h1>
          <p>维护企业资料，处理客户咨询，准备直播口播。</p>
        </section>
        <section className="support-login-form">
          <h2>{register ? '创建账号' : '登录工作台'}</h2>
          <Tabs activeKey={register ? 'register' : 'login'} onChange={key => { setRegister(key === 'register'); setError(''); }}
            items={[{ key: 'login', label: '登录' }, { key: 'register', label: '注册' }]} />
          <form onSubmit={submit}>
            <label className="assistant-field">
              用户名
              <Input required autoComplete="username" value={username} onChange={event => setUsername(event.target.value)} />
            </label>
            {register && <>
              <label className="assistant-field">
                邮箱
                <Input required type="email" autoComplete="email" value={email} onChange={event => setEmail(event.target.value)} />
              </label>
              <Radio.Group value={userType} onChange={event => setUserType(event.target.value)} aria-label="账号身份">
                <Radio value="customer">客户</Radio>
                <Radio value="admin">管理员</Radio>
              </Radio.Group>
              {userType === 'admin' && <label className="assistant-field">
                管理员注册口令
                <Input.Password required value={adminCode} onChange={event => setAdminCode(event.target.value)} />
              </label>}
            </>}
            <label className="assistant-field">
              密码
              <Input.Password required autoComplete={register ? 'new-password' : 'current-password'} value={password}
                onChange={event => setPassword(event.target.value)} />
            </label>
            {error && <Alert type="error" message={error} showIcon />}
            <Button type="primary" htmlType="submit" loading={loading} block>{register ? '注册并登录' : '登录'}</Button>
          </form>
        </section>
      </div>
    </main>
  );
}
