import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { Button } from '../components/common/Button';
import { PageHeader } from '../components/layout/PageHeader';

export function HomePage() {
  const navigate = useNavigate();
  const [adminOpen, setAdminOpen] = useState(false);
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const login = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setBusy(true); setError('');
    try {
      const response = await fetch('/api/v1/admin/login', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password }) });
      if (!response.ok) { setError(response.status === 503 ? '관리자 로그인에 연결할 수 없습니다.' : '비밀번호를 확인해 주세요.'); return; }
      setAdminOpen(false); setPassword(''); navigate('/admin');
    } catch { setError('로그인 서버에 연결하지 못했습니다.'); }
    finally { setBusy(false); }
  };

  return (
    <>
      <section className="absolute inset-x-0 top-0 bottom-[var(--bottom-nav-height)] overflow-hidden bg-[#d9c8b7]">
        <img
          src="/images/prebot_background.png"
          alt="따뜻한 자연광 아래 놓인 아이스 카페라떼"
          className="prebot-ken-burns h-full w-full object-cover object-center"
        />
        <div className="absolute inset-0 bg-gradient-to-b from-[#f5ebdf]/10 via-transparent to-[#cfae8b]/[0.02]" />

        <div aria-hidden="true" className="prebot-grain pointer-events-none absolute inset-0" />

        <PageHeader className="absolute inset-x-0 top-0 bg-[#fbf8f2]" />
        <button type="button" onClick={() => setAdminOpen(true)} className="absolute right-6 top-8 z-10 rounded-full border border-[#d8cbbd] bg-[#fffaf4] px-3 py-1.5 text-[11px] font-semibold text-[#6e5b4c] shadow-sm">관리자 화면</button>

        <div className="absolute bottom-[15%] left-6 sm:left-8">
          <p className="mb-5 font-serifbrand text-[12px] font-medium uppercase leading-[1.65] tracking-[0.19em] text-[#3e3128]">
            <span className="sr-only">Your order, prepared smarter.</span>
            <span aria-hidden="true" className="prebot-reveal"><span>YOUR ORDER,</span></span>
            <span aria-hidden="true" className="prebot-reveal"><span>PREPARED SMARTER.</span></span>
          </p>
          <Button
            size="lg"
            onClick={() => navigate('/menu')}
            className="min-w-[174px] border-black/5 bg-[#2d231d]/95 px-8 shadow-prebot-soft"
          >
            <span className="text-[17px]">주문하기</span>
            <span aria-hidden="true" className="text-[22px] font-light leading-none">→</span>
          </Button>
        </div>
      </section>
      {adminOpen && <div className="fixed inset-0 z-[100] flex items-center justify-center bg-[#17110d]/50 px-5" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setAdminOpen(false); }}><section role="dialog" aria-modal="true" aria-labelledby="admin-login-title" className="w-full max-w-sm rounded-3xl bg-[#fbf8f2] p-6 shadow-2xl"><h2 id="admin-login-title" className="text-xl font-bold text-[#30251f]">관리자 로그인</h2><p className="mt-2 text-sm text-[#756b63]">관리자 비밀번호를 입력해 주세요.</p><form onSubmit={login} className="mt-5"><label htmlFor="home-admin-password" className="text-sm font-semibold">비밀번호</label><input id="home-admin-password" type="password" autoFocus required autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} className="prebot-password-input mt-2 w-full rounded-xl border border-[#d8cbbd] px-4 py-3" />{error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}<div className="mt-5 flex gap-3"><button type="button" onClick={() => { setAdminOpen(false); setError(''); setPassword(''); }} className="w-1/2 rounded-full border border-[#d8cbbd] py-3">취소</button><button disabled={busy} className="w-1/2 rounded-full bg-[#167962] py-3 font-semibold text-white">{busy ? '확인 중…' : '확인'}</button></div></form></section></div>}
    </>
  );
}
