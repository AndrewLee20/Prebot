import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { AdminBoardPage } from './AdminBoardPage';
import '../styles/admin-access.css';

type AccessState = 'checking' | 'login' | 'authenticated' | 'unavailable';

export function AdminAccessPage() {
  const [state, setState] = useState<AccessState>('checking');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    void fetch('/api/v1/admin/session', { credentials: 'same-origin', cache: 'no-store' })
      .then((response) => { if (active) setState(response.ok ? 'authenticated' : response.status === 401 ? 'login' : 'unavailable'); })
      .catch(() => { if (active) setState('unavailable'); });
    return () => { active = false; };
  }, []);

  const onAuthLost = useCallback(() => { setState('login'); setError('로그인이 만료되었습니다. 다시 로그인해 주세요.'); }, []);
  const onLogout = useCallback(() => {
    void fetch('/api/v1/admin/logout', { method: 'POST', credentials: 'same-origin' }).finally(() => {
      setState('login'); setPassword(''); setError('');
    });
  }, []);

  const login = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting || !password) return;
    setSubmitting(true);
    setError('');
    try {
      const response = await fetch('/api/v1/admin/login', {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password }),
      });
      if (response.status === 503) { setState('unavailable'); return; }
      if (!response.ok) { setError('비밀번호를 확인해 주세요.'); return; }
      setPassword('');
      setState('authenticated');
    } catch {
      setError('로그인 서버에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.');
    } finally {
      setSubmitting(false);
    }
  };

  if (state === 'authenticated') return <AdminBoardPage onAuthLost={onAuthLost} onLogout={onLogout} />;
  return <main className="admin-access"><section className="admin-access-panel"><a className="admin-access-order-link" href="/">주문 화면</a><img src="/images/Logo_prebot.png" alt="Prebot" /><span>ADMIN OPERATIONS</span>
    {state === 'checking' ? <p>관리자 로그인 확인 중…</p> : state === 'unavailable' ? <><h1>관리자 화면 연결 불가</h1><p>인증 서버 설정 또는 연결 상태를 확인해 주세요.</p><button type="button" onClick={() => window.location.reload()}>다시 확인</button></> : <><h1>관리자 로그인</h1><p>주문 현황을 보려면 관리자 비밀번호를 입력해 주세요.</p><form onSubmit={login}><label htmlFor="admin-password">비밀번호</label><input className="prebot-password-input" id="admin-password" type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" autoFocus required /><button disabled={submitting}>{submitting ? '로그인 중…' : '로그인'}</button></form>{error && <p className="admin-access-error" role="alert">{error}</p>}</>}
  </section></main>;
}
