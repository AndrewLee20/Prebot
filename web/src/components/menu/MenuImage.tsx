import { useState } from 'react';

interface MenuImageProps {
  src: string;
  alt: string;
  /** 작은 썸네일에서는 실패 문구 대신 아이콘만 보여준다. */
  compact?: boolean;
}

export function MenuImage({ src, alt, compact = false }: MenuImageProps) {
  const [status, setStatus] = useState<'loading' | 'loaded' | 'error'>('loading');

  return (
    <div className="relative h-full w-full" aria-busy={status === 'loading'}>
      {status === 'loading' && <div aria-hidden="true" className="prebot-skeleton absolute inset-0" />}
      {status === 'error' ? (
        <span
          role={alt ? 'img' : undefined}
          aria-label={alt ? `${alt} 이미지를 불러오지 못했어요` : undefined}
          className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-[#e9dfd4] px-2 text-center text-xs text-[#746a61]"
        >
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" className={compact ? 'h-5 w-5' : 'h-8 w-8'}>
            <path d="M5 8h12v6a5 5 0 0 1-5 5h-2a5 5 0 0 1-5-5V8Z" />
            <path d="M17 10h1.5a2.5 2.5 0 0 1 0 5H17M9 3v2M13 3v2" />
          </svg>
          {!compact && <span aria-hidden="true">이미지 준비 중</span>}
        </span>
      ) : (
        <img
          src={src}
          alt={alt}
          onLoad={() => setStatus('loaded')}
          onError={() => setStatus('error')}
          className={`prebot-menu-image h-full w-full object-cover group-hover:scale-[1.015] ${status === 'loaded' ? 'opacity-100' : 'opacity-0'}`}
        />
      )}
    </div>
  );
}
