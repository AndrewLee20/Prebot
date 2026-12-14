# Prebot Human-Centered Integration

기존 고객 주문 웹, 관리자 대기열과 Python 연구용 시뮬레이터를 묶어 주문 접수부터 직원의 순서 조정, 장치 배정, 시뮬레이션 준비 완료와 예외 처리까지 시연하는 통합 프로젝트입니다. 두 원본 경로는 수정하지 않았습니다.

## 프로젝트 구성

- `web/`: React·TypeScript·Vite 고객 주문 화면, `/admin`, Vercel Functions와 SQL 마이그레이션
- `python/`: 기존 주문 파서·재고·안전·규칙 복구·`SimulatedRobotExecutor` 및 새 장치 API 실행기
- `web/api/migrations/005_human_centered_queue.sql`: 기존 주문 테이블을 확장하는 대기열 버전, 순서, 감사 로그 마이그레이션

주문 JSON `schemaVersion: 1`, `orderUid` 식별자, 주문 접수 API의 `Idempotency-Key: orderUid` 계약을 유지합니다. `orderId`는 서버가 발급하고 접수 응답에서 화면이 갱신합니다. 주문의 전체 `supplies`는 저장하며 Python 실행기는 `cup`의 `S`·`Tall`·`Venti`와 `straw`만 시뮬레이션 대상으로 삼습니다. 뚜껑·포크·물티슈와 지원하지 않는 컵 규격은 주문에서 제거하지 않고 시뮬레이션에서 제외하거나 경고로 남깁니다.

## 실행 환경

### 웹

```bash
cd web
npm ci
npm test
npm run build
npm run dev
```

Vercel API와 관리자 로그인을 포함한 로컬 실행에는 `vercel dev`와 다음 서버 전용 환경변수가 필요합니다. `.env.example`에는 빈 값과 설명만 두었습니다.

```text
DATABASE_URL=postgresql://USER:PASSWORD@HOST/DATABASE
ADMIN_PASSWORD_SHA256=<관리자 비밀번호의 SHA-256 16진수 해시>
ADMIN_SESSION_SECRET=<최소 32자의 무작위 서버 비밀값>
JETSON_DEVICE_ID=jetson-main
JETSON_DEVICE_TOKEN=<장치 인증 비밀값>
VERCEL_AUTOMATION_BYPASS_SECRET=<배포 보호 우회 비밀값>
```

이 값은 서버 환경에만 설정합니다. `VITE_` 접두사를 붙이지 마세요.

### Python 시뮬레이터

기존 Python 의존성에 맞는 Python 3.11 이상 가상환경에서 `python/requirements.txt`를 설치합니다.

```bash
cd python
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m integration.worker
```

실행기에 필요한 환경변수:

```text
PREBOT_API_BASE_URL=https://your-vercel-project.vercel.app
JETSON_DEVICE_TOKEN=<장치 인증 비밀값>
VERCEL_AUTOMATION_BYPASS_SECRET=<배포 보호 우회 비밀값>
PREBOT_RUNTIME_DIR=./runtime
PREBOT_WORKER_ONCE=0
PREBOT_SIMULATION_TIME_SCALE=0.1
```

`PREBOT_RUNTIME_DIR`에는 로컬 worker 재시도 상태와 재고가 기록됩니다. 이 경로는 버전 관리에 넣지 마세요. 시뮬레이션은 각 작업의 기준 시간에 `PREBOT_SIMULATION_TIME_SCALE`을 곱해 진행 이벤트가 보이도록 합니다. `0`이면 대기 없이 실행됩니다. 새 실행기는 시뮬레이션 모드만 claim하며 실제 OMX·SmolVLA 명령은 보내지 않습니다. `PREBOT_WORKER_ONCE=1`은 주문을 한 번 확인하고 종료합니다.

## DB 마이그레이션

격리된 테스트 DB나 적용 대상 DB에서 다음 순서로 실행합니다. 운영 DB에는 이 프로젝트가 자동으로 연결하거나 마이그레이션하지 않습니다.

1. `web/api/migrations/001_create_prebot_orders.sql`
2. `web/api/migrations/002_jetson_executions.sql`
3. `web/api/migrations/003_progress_and_warning_events.sql`
4. `web/api/migrations/004_unique_order_numbers.sql`
5. `web/api/migrations/005_human_centered_queue.sql`

5번은 `prebot_queue_state`의 단일 버전 잠금 행, 대기 주문의 `queue_position`, 변경 감사 로그를 추가하고 실행 모드에 `simulation`을 허용합니다. 기존 주문 JSON/테이블을 교체하지 않습니다. 오래된 queued 주문의 순서는 `received_at`, 그 다음 `order_uid` 기준으로 초기화합니다.

## 시연 절차

1. 웹에서 서로 다른 주문을 여러 건 접수합니다. 고객 화면의 주문 내역과 관리자 보드의 서버 발급 주문 번호를 확인합니다.
2. `/admin`에서 **현재 준비 순서**를 확인하고 대기 주문을 위·아래로 바꾼 뒤 저장합니다. FIFO 복원은 접수 시각과 UID 순으로 되돌립니다.
3. Python worker를 실행하면 서버 대기열의 첫 주문이 claim되어 완료될 때까지 잠깁니다. 그동안 관리자는 아직 대기 중인 주문 순서를 조정할 수 있습니다.
4. 첫 주문이 완료된 뒤 다음 claim이 수정된 순서를 따르는지 보고, 관리자 주문 카드에서 시뮬레이션 상태·단계·완료를 확인합니다.
5. 부족 재고, 지원하지 않는 컵 규격, 안전 중단 시 경고와 확인 필요 상태를 확인합니다. 보류 주문은 직원이 재고 보충과 안전을 확인한 뒤 **재고 보충 후 재개**로 대기열 끝에 다시 넣습니다.

전송 테스트(`transport_test`), Python 시뮬레이션(`simulation`), 실제 로봇 실행(`robot`)은 별도 모드입니다. UI는 실제 로봇 완료를 `robot_executed` 이벤트가 확인될 때만 표시합니다.

## 순서 충돌·보류 정책

- 초기 FIFO는 `(received_at, order_uid)` 순입니다. 새 주문은 현재 대기열 끝에 배정합니다.
- 관리자는 모든 queued UID와 읽은 `queueVersion`을 보내 순서를 바꿉니다. Jetson claim, 신규 주문, 관리자 변경은 같은 DB 행을 잠그므로 한 번에 하나만 반영됩니다.
- 오래된 `expectedVersion` 또는 대기 주문 구성이 달라진 요청은 `409`입니다. UI는 최신 목록을 가져와 편집 내용을 다시 보여 줍니다.
- claim이 성공하면 해당 주문은 queued에서 제거되고 순서 편집 대상에서 빠집니다. 현재 실행이 끝나기 전 동일 장치의 추가 claim은 반환되지 않습니다.
- 재고 부족·안전 위험·상태 불확실은 blocking warning과 `needs_review`로 보류하며, 다른 대기 주문은 계속 처리할 수 있습니다. 직원이 재고·안전을 확인하고 다시 활성화하면 기존 접수 시각과 무관하게 queue tail에 놓입니다.
- 이벤트 UUID와 claim 요청 UUID는 네트워크 재시도에서 동일 값을 재사용합니다. worker가 실행 중 재시작되어 결과를 알 수 없으면 다시 로봇 동작을 시도하지 않고 확인 필요로 전환합니다.
- worker의 복구는 Python 규칙만 허용합니다. 재시도 한도, 동일 규격 교체 가능 여부, 안전 정지를 검사하며 이 흐름에서 GPT/JEV 호출은 0회입니다.

## 검증

```bash
cd web
npm test
npm run build
cd ../python
python -m unittest discover -s tests -v
```

격리 PostgreSQL의 마이그레이션 검증 스크립트는 `web/tests/queue_migration.integration.sql`입니다. DB 마이그레이션 후 disposable DB에서 다음과 같이 실행합니다.

```bash
psql "$TEST_DATABASE_URL" -v ON_ERROR_STOP=1 -f web/tests/queue_migration.integration.sql
```

실서비스 주문 API/관리자 세션/장치 토큰의 전체 브라우저 흐름은 Vercel 및 격리 DB 자격 증명이 있어야 실행할 수 있습니다. 이번 작업은 운영 사이트와 운영 DB를 호출하지 않습니다.

## 실제 로봇 연동 인터페이스

실물 로봇 연결은 향후 별도 어댑터에서 맡깁니다. 어댑터 입력은 API `claim`이 반환하는 기존 OrderPayload와 `runId`입니다. `RobotExecutor` 구현은 주문 UID에 속한 검증된 `RobotTask`를 순차 실행하고, 시작/진행/완료/실패 결과를 `POST /api/v1/device/jobs/{runId}/events`로 보고해야 합니다. 실제 동작에는 별도의 물리 안전 인터록, 비상 정지 확인, 로봇 드라이버 검증이 필요합니다. Python 연구용 GPT/JEV 스케줄러와 MLflow 분석 코드는 `python/` 안에서 보존되며 운영 순서를 결정하지 않습니다.
