# Prebot

## 로컬 주문 웹과 관리자 대기열 실행

이 실행 방법은 `web/.local-postgres`에 비어 있는 로컬 테스트 DB를 만들고, `api/migrations/001`~`005`를 적용합니다. `web/.env.local`은 로컬 DB 주소와 로컬 전용 로그인 정보로 설정됩니다. 운영 DB나 배포 환경에는 접속하지 않습니다.

1. 터미널에서 아래 명령을 실행합니다.

   ```bash
   cd web
   ./scripts/setup-local-db.sh
   npm run dev -- --host 127.0.0.1
   ```

   macOS가 PostgreSQL 실행 권한을 묻는 경우 허용해 주세요. 마지막 명령을 실행한 터미널은 열어 둡니다.
2. 브라우저에서 `http://127.0.0.1:5173`을 열어 주문을 만들고, `http://127.0.0.1:5173/admin`에서 관리자 로그인 후 대기 순서를 바꿉니다. 관리자 비밀번호는 `web/.local-admin-password` 파일에 자동 생성됩니다.
3. 작업을 마친 뒤 `./scripts/stop-local-db.sh`를 실행하면 로컬 DB를 종료할 수 있습니다. 데이터는 `web/.local-postgres`에 남아 다음 실행에도 유지됩니다.

다음부터는 `web` 폴더에서 `./scripts/setup-local-db.sh`와 `npm run dev -- --host 127.0.0.1`을 실행하면 됩니다.
`PREBOT_LOCAL_DATABASE=1`일 때만 PostgreSQL 드라이버를 사용하며, 배포 환경은 기존 Neon 연결을 계속 사용합니다.

가천대학교 P-학기 프로젝트의 React + TypeScript + Vite 기반 카페 주문 웹입니다.

## 실행

Node.js 20.19 이상 또는 22.12 이상의 호환 버전에서 실행하세요.

```bash
npm ci
npm run dev
```

## 검증 및 빌드

```bash
npm test
npm run build
npm run preview
```

- `npm test`: 주문 JSON, 메뉴 옵션 검증, 물품 수량 계산 테스트
- `npm run build`: TypeScript 검사 후 `dist/`에 배포 파일 생성
- `npm run preview`: 생성한 배포 파일을 로컬에서 확인

배포할 때는 `npm ci`와 `npm run build`를 실행한 뒤 `dist/`를 배포하세요.
클라이언트 라우팅(`/menu`, `/cart`, `/orders`)을 위해 호스팅 서비스에서
존재하지 않는 경로를 `index.html`로 연결하는 설정이 필요합니다.

## 현재 기능

- 홈, 메뉴 카테고리 및 옵션 선택
- 장바구니 수량 변경·삭제와 주문 확인
- 주문내역 표시와 픽업 완료 주문 삭제
- 브라우저 로컬 저장, 날짜 변경 시 주문내역·주문번호 초기화
- 주문 JSON 데이터 구성 및 필요한 물품 수량 계산

주문내역은 서버 접수에 성공한 뒤 브라우저 `localStorage`에도 저장합니다. 접수 실패 시 주문 완료 화면으로 이동하지 않습니다.
기존 JSON 명세와 예시는 [이전 직접 전송 방식 참고 문서](./docs/JETSON_INTEGRATION.md)에 보존되어 있습니다.
주문 완료 시 콘솔에 출력하는 주문 JSON은 `VITE_ORDERS_API_URL`로 지정한 백엔드에
같은 JSON 본문으로 `POST`합니다. API 주소 설정은 `.env.example`을 참고하세요.

## 주문 API 및 PostgreSQL

- Vercel Functions 주문 API: `POST /api/v1/orders` (`api/v1/orders.ts`)
- Neon PostgreSQL 연결: Vercel Marketplace의 Neon 통합을 사용하고 서버 전용 `DATABASE_URL`을 주입
- JSON 원문은 `prebot_orders.payload`의 `JSONB`로 보관하고, 주문 고유 ID는 `order_uid` 기본 키로 중복을 막음
- 스키마는 `api/migrations/001_create_prebot_orders.sql`을 Neon SQL Editor에서 한 번 실행
- API/프론트 빌드와 서버 TypeScript 검사는 `npm run build`에 포함

## 관리자 대시보드

- 경로: `/admin` (태블릿 가로 화면 최적화)
- 관리자 비밀번호 로그인 후 12시간 동안 유지되는 HttpOnly 세션 쿠키로 접근하며, `GET /api/v1/admin/orders`는 서버에서 세션을 검사
- 운영 환경에 `ADMIN_PASSWORD_SHA256`(강력한 비밀번호의 SHA-256 hex)과 `ADMIN_SESSION_SECRET`(32자 이상의 무작위 값)을 Secret으로 설정
- `GET /api/v1/admin/orders`를 2.5초마다 조회해 주문 큐, 선택 주문의 세부 단계, Jetson 수신 여부와 경고를 자동 갱신
- 주문 카드 선택 시 컵·뚜껑·부자재·픽업존 이송 상태를 한 화면에서 확인
- Jetson의 `warning` 또는 `failed` 이벤트가 도착하면 자동 경고 팝업 표시
- 로컬 Vite만 실행하면 관리자 API가 없어 로그인할 수 없으므로 `vercel dev`와 관리자 인증 환경변수를 사용

세부 상태와 예외 상황은 Jetson 이벤트 API로 전송합니다. 운영 DB에는
`api/migrations/003_progress_and_warning_events.sql`을 적용해야 합니다.

```json
{
  "event_id": "UUID",
  "event_type": "progress",
  "reported_at": "2026-12-02T14:32:10+09:00",
  "payload": {
    "step_id": "lid",
    "step_label": "뚜껑 준비",
    "state": "in_progress",
    "progress": 62
  }
}
```

```json
{
  "event_id": "UUID",
  "event_type": "warning",
  "reported_at": "2026-12-02T14:32:10+09:00",
  "payload": {
    "code": "ITEM_DROPPED",
    "message": "로봇이 이동 중 물품을 놓쳤습니다.",
    "severity": "critical",
    "blocking": true
  }
}
```

## 파일 구조

```text
src/
  components/
    common/     # 공통 버튼, 확인·알림 모달
    layout/     # 앱 프레임, 로고 헤더, 페이지 본문, 하단 내비게이션
    menu/       # 메뉴 카드, 카테고리, 옵션
    cart/       # 장바구니 항목
    order/      # 주문 진행 상태
  pages/        # 화면별 구성
  store/        # 장바구니·주문 상태 및 로컬 저장
  services/     # 주문 검증, JSON 생성, 물품 계산
  data/         # 메뉴 데이터
  types/        # 공통 타입
  styles/       # 전역 스타일
  router/       # 화면 경로
public/images/  # 로고, 홈 배경, 메뉴 이미지
tests/          # 주문 관련 테스트
docs/           # 개발 요구사항 및 이전 단계 변경 기록
```

`AppShell`이 하단 내비게이션을 관리합니다. 메뉴·장바구니·주문내역은
`PageContent`로 헤더와 스크롤 영역을 공유하며, 홈은 이미지 배치를 유지합니다.
색상과 디자인 설정은 `tailwind.config.ts`, 내비게이션 높이는
`src/styles/globals.css`의 `--bottom-nav-height`에서 관리합니다.

## Git 관리

`node_modules/`, `dist/`, TypeScript 빌드 캐시와 자동 생성 설정 파일은
Git에 포함하지 않습니다. 원본 이미지와 `package-lock.json`은 유지합니다.

이전 개발 문서는 [docs](./docs)에 보관했습니다.
