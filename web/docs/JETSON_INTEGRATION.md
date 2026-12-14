# Prebot 웹 ↔ Jetson API 계약

계약 버전: v1  
현재 주문 payload: `schemaVersion: 1`  
실행 모드: `transport_test` (전송 확인), `simulation` (Python 시뮬레이터), `robot` (실물 연동 대상)

## 기본 주소

Production 배포를 완료했고, 아래 Vercel production alias를 고정 주소로 연결했습니다.

```text
https://prebot-jetson-api-61695552.vercel.app
```

API 경로는 아래 표에 기재한 그대로 사용합니다. Vercel 배포 보호가 켜져 있으므로 Jetson 요청에는 `x-vercel-protection-bypass` 헤더도 필요합니다. 이 헤더 값은 팀 비밀 저장소에 공유해야 합니다. Preview deployment 주소는 바뀔 수 있으므로 Jetson 설정에 사용하지 않습니다.

## 인증과 운용 원칙

- 모든 `/api/v1/device/**` 경로는 HTTPS와 `Authorization: Bearer <JETSON_DEVICE_TOKEN>`을 요구합니다.
- Vercel deployment protection을 유지합니다. Jetson에는 별도의 `x-vercel-protection-bypass: <VERCEL_AUTOMATION_BYPASS_SECRET>` 헤더를 설정합니다.
- 두 값은 Jetson 서버에만 보관합니다. 코드, 로그, 웹 번들, 저장소, 주문 payload에 넣지 않습니다.
- 현재 프로젝트는 `JETSON_DEVICE_ID`와 `JETSON_DEVICE_TOKEN` 환경변수로 장치 하나를 인증합니다. 장치 ID는 요청 본문에서 받지 않습니다.
- 토큰이 유출되면 즉시 교체하고 기존 토큰을 폐기합니다. 팀원마다 토큰을 나눠야 할 때는 장치별 DB credential registry를 추가합니다.
- 이 API는 서버 간 호출이므로 브라우저 CORS 허용을 설정하지 않습니다.
- 첫 연결은 `transport_test`로만 처리합니다. 실제 로봇 실행은 이 API의 계약 범위에 포함되지 않습니다.

Vercel Production 환경변수:

```text
DATABASE_URL                 # 이미 구성된 Neon 연결 문자열
JETSON_DEVICE_ID=jetson-main # 서버가 인증에 사용하는 장치 식별자
JETSON_DEVICE_TOKEN          # 임의의 고엔트로피 비밀값, VITE_ 접두사 금지
```

`VERCEL_AUTOMATION_BYPASS_SECRET`은 Vercel 배포 보호 설정에서 발급·관리합니다. 브라우저용 `VITE_` 변수로 설정하지 않습니다.

## API

### 0. API 상태 확인

```http
GET /api/v1/health
```

`200 { "status": "ok", "service": "prebot-api", "version": 1 }`를 반환합니다. 비밀 정보나 데이터베이스 연결 문자열은 노출하지 않습니다.

### 1. 주문 접수 (웹 → API)

```http
POST /api/v1/orders
Content-Type: application/json
Idempotency-Key: <orderUid>
```

본문은 기존 키오스크 JSON과 동일합니다. 신규 주문은 `201`, 같은 `orderUid`와 같은 본문 재요청은 `200`, 같은 ID에 다른 본문은 `409`입니다. 주문이 접수되면 DB 상태는 `queued`가 됩니다.

### 2. 다음 주문 배정 (Jetson → API)

```http
POST /api/v1/device/jobs/claim
Authorization: Bearer <JETSON_DEVICE_TOKEN>
x-vercel-protection-bypass: <VERCEL_AUTOMATION_BYPASS_SECRET>
Content-Type: application/json
```

```json
{ "claim_request_id": "0db70ba7-4dde-4f77-8ea6-79ab93642f84", "execution_mode": "simulation" }
```

`claim_request_id`는 claim 시도 전에 생성하여 결과가 불명확한 재시도에서도 **같은 값**을 사용합니다. 새 claim 시도에는 새 UUID를 사용합니다. `execution_mode`를 생략하면 `transport_test`입니다. Python 통합 worker는 `simulation`으로만 claim합니다.

할당된 주문은 `200`과 함께 반환됩니다. 기존 주문 JSON은 `order` 아래 변경 없이 포함합니다.

```json
{
  "runId": "e7e71661-38b2-486c-a327-a123137fa3d4",
  "orderUid": "1eef0cc8-2f48-4608-8644-7c6499dd0150",
  "attemptNo": 1,
  "executionMode": "simulation",
  "state": "claimed",
  "order": {
    "schemaVersion": 1,
    "orderUid": "1eef0cc8-2f48-4608-8644-7c6499dd0150",
    "orderId": 1,
    "orderDate": "2026-11-30",
    "orderTime": "18:28:07",
    "orderType": "takeout",
    "supplies": [{ "item": "cup", "size": "Venti", "quantity": 1 }],
    "items": [{ "menu": "Americano", "temperature": "ICE", "size": "Venti", "quantity": 1 }]
  }
}
```

대기 주문이 없거나 이 장치가 이미 미완료 작업을 가지고 있으면 `204 No Content`입니다. 같은 장치의 동시 claim은 DB transaction lock으로 직렬화합니다. 여러 Jetson이 있는 경우 서로 다른 장치는 서로 다른 대기 주문을 가져갈 수 있습니다.

### 3. 작업 상태 조회

```http
GET /api/v1/device/jobs/{runId}
Authorization: Bearer <JETSON_DEVICE_TOKEN>
x-vercel-protection-bypass: <VERCEL_AUTOMATION_BYPASS_SECRET>
```

할당된 장치 소유의 작업만 조회됩니다. 다른 장치의 `runId`이거나 없는 ID는 `404`입니다. 응답은 배정 응답과 같은 작업 식별 필드 및 기존 `order` payload를 포함하며 `claimedAt`, `updatedAt`을 추가합니다.

### 4. 작업 이벤트 보고

```http
POST /api/v1/device/jobs/{runId}/events
Authorization: Bearer <JETSON_DEVICE_TOKEN>
x-vercel-protection-bypass: <VERCEL_AUTOMATION_BYPASS_SECRET>
Content-Type: application/json
```

```json
{
  "event_id": "cb48433d-b6dd-426a-92f8-fb086ec74b52",
  "event_type": "received",
  "reported_at": "2026-11-30T09:30:08.000Z",
  "payload": { "message": "stored locally" }
}
```

`payload`는 선택적 객체이며 API는 내용을 그대로 이력에 보관합니다. `event_id`는 동일 이벤트의 재시도에서 재사용합니다. 같은 ID와 내용은 `200` 및 `duplicate: true`, 같은 ID에 다른 내용이면 `409`입니다.

허용 상태 전이는 다음과 같습니다.

| 이벤트 | 허용되는 현재 상태 | 새 상태 |
|---|---|---|
| `received` | `claimed` | `received` |
| `started` | `received` | `running` |
| `completed` | `running` | `completed` |
| `failed` | `claimed`, `received`, `running` | `failed` |
| blocking `warning` | `claimed`, `received`, `running` | `needs_review` |
| `progress` 또는 non-blocking `warning` | `running` (warning은 claimed/received도 가능) | 상태 유지 |

잘못된 전이는 `409 INVALID_STATE_TRANSITION`입니다. 완료/실패/needs_review 뒤 해당 run은 종료됩니다. 실행 결과가 불명확하면 자동 재실행하지 말고 blocking warning으로 직원 확인 상태를 남깁니다. 실제 동작의 exactly-once 실행은 이 API가 보장하지 않습니다.

### 5. 관리자 준비 순서

`GET /api/v1/admin/orders`는 관리자 세션을 요구하고 `queueVersion` 및 queued 주문별 `queuePosition`을 반환합니다. `POST /api/v1/admin/queue`도 관리자 세션을 요구합니다.

```json
{"action":"reorder","expectedVersion":4,"orderUids":["queued-order-uid-1","queued-order-uid-2"]}
```

FIFO 복원은 `action: "fifo_restore"`를 보냅니다. 신규 주문, 관리자 순서 변경, 장치 claim은 같은 대기열 버전 행 잠금으로 직렬화됩니다. 오래된 버전이나 현재 대기 주문과 맞지 않는 UID 목록은 `409`와 현재 대기 순서를 돌려줍니다. 재고와 안전 확인 뒤 `POST /api/v1/admin/orders/reactivate`에 `orderUid`, `expectedVersion`, `confirmRestocked: true`를 보내 보류 주문을 재개할 수 있으며, 항상 대기열 끝에 놓입니다. `prebot_queue_audit`에는 변경자 구분, 시각, 버전, 전후 UID 목록이 기록됩니다. 관리자 계정은 현재 공유 세션이므로 개별 직원 이름은 식별하지 않습니다.

### 6. Python 시뮬레이션

Python worker는 `cup` 규격 `S`·`Tall`·`Venti`와 `straw`만 시뮬레이션합니다. 뚜껑·포크·물티슈 및 지원하지 않는 컵 규격은 주문 JSON에 보존하고 로봇 작업에서 제외합니다. 지원 작업이 없는 주문은 `completed`에 `no_robot_work: true`, `simulation_executed: false`를 담습니다. 시뮬레이션 진행에는 `simulation_executed: true`, 실제 로봇 진행에는 `robot_executed: true`를 사용합니다. 전송 테스트는 로봇 준비 완료로 표시하지 않습니다.

## 응답 및 오류

성공한 이벤트 응답:

```json
{ "runId": "e7e71661-38b2-486c-a327-a123137fa3d4", "state": "received", "duplicate": false }
```

오류 응답은 다음 형식입니다.

```json
{ "error": { "code": "UNAUTHORIZED", "message": "Bearer 인증이 필요합니다." } }
```

일반 오류 코드: `UNAUTHORIZED` (401), `INVALID_REQUEST`/`INVALID_EVENT` (400), `NOT_FOUND` (404), `INVALID_STATE_TRANSITION`/`EVENT_ID_CONFLICT` (409), `PAYLOAD_TOO_LARGE` (413), `UNSUPPORTED_MEDIA_TYPE` (415), `SERVER_MISCONFIGURED` (503), `INTERNAL_ERROR` (500). 재시도 시 5xx 또는 네트워크 오류에만 exponential backoff를 적용하고, `claim_request_id` 또는 `event_id`는 재시도 동안 유지합니다.

## Jetson 호출 예시 (Python)

토큰 값은 코드에 직접 입력하지 않고 Jetson OS의 환경변수/secret store에서 읽습니다.

```python
import os
import uuid
import requests

BASE_URL = os.environ["PREBOT_API_BASE_URL"].rstrip("/")
HEADERS = {
    "Authorization": f"Bearer {os.environ['JETSON_DEVICE_TOKEN']}",
    "x-vercel-protection-bypass": os.environ["VERCEL_AUTOMATION_BYPASS_SECRET"],
    "Content-Type": "application/json",
}

claim_id = str(uuid.uuid4())  # timeout 재시도에도 같은 claim_id 사용
response = requests.post(
    f"{BASE_URL}/api/v1/device/jobs/claim",
    headers=HEADERS,
    json={"claim_request_id": claim_id},
    timeout=(5, 20),
)
if response.status_code == 204:
    print("no queued order")
elif response.ok:
    job = response.json()
    order = job["order"]  # 기존 주문 JSON
    print(job["runId"], order["orderUid"], order["supplies"])
else:
    response.raise_for_status()
```

## DB 및 파일

- 주문 원문 JSONB: `prebot_orders.payload`
- 작업 배정/시도: `prebot_executions`
- 재시도 가능한 이벤트 이력: `prebot_execution_events`
- DB migration: `api/migrations/002_jetson_executions.sql`

배정과 이벤트 저장은 `orderUid` 및 UUID 기반으로 idempotent 처리합니다. 일일 증가 번호인 `orderId`는 식별/중복 방지 키가 아닙니다.
