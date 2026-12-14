"""Order-scoped simulator worker for the Vercel device API.

Run with ``python -m integration.worker`` after setting the environment
variables documented in README.md. No live robot or LLM is invoked here.
"""
from __future__ import annotations

import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import requests

from core.inventory_manager import InventoryManager
from core.order_parser import OrderParser
from core.recovery_manager import RecoveryManager
from core.robot_state_manager import RobotStateManager
from core.rule_based_recovery_manager import RuleBasedRecoveryManager
from core.safety_manager import SafetyManager
from executor.simulated_executor import SimulatedRobotExecutor
from planner.cost_calculator import CostCalculator
from schemas.order import OrderPayload
from schemas.robot_state import EnvironmentState


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = Path(os.getenv("PREBOT_RUNTIME_DIR", str(ROOT / "runtime")))
SAMPLE_STATE = ROOT / "data" / "robot_state.json"
STATE_PATH = RUNTIME / "worker_state.json"
ENV_PATH = RUNTIME / "robot_state.json"
SUPPORTED_SIZES = {"S", "Tall", "Venti"}
CLOSED_STATES = {"completed", "failed", "needs_review"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class ApiClient:
    """Small retrying client; a given POST body is reused byte-for-byte."""

    def __init__(self, base_url: str, device_token: str, bypass: str, session=None):
        self.base_url = base_url.rstrip("/")
        self.session = session or requests.Session()
        self.headers = {
            "Authorization": f"Bearer {device_token}",
            "x-vercel-protection-bypass": bypass,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def post(self, path: str, body: dict, *, allow_204=False):
        encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        return self._send(lambda: self.session.post(
            f"{self.base_url}{path}", headers=self.headers,
            data=encoded, timeout=(5, 25),
        ), allow_204=allow_204)

    def get(self, path: str):
        return self._send(lambda: self.session.get(
            f"{self.base_url}{path}", headers=self.headers, timeout=(5, 25),
        ))

    def _send(self, request, *, allow_204=False):
        last_error = None
        for attempt in range(5):
            try:
                response = request()
                if allow_204 and response.status_code == 204:
                    return None
                if response.status_code >= 500:
                    last_error = RuntimeError(f"server returned {response.status_code}")
                else:
                    response.raise_for_status()
                    return response.json()
            except requests.HTTPError as exc:
                if exc.response is not None and exc.response.status_code < 500:
                    raise
                last_error = exc
            except (requests.RequestException, ValueError) as exc:
                last_error = exc
            if attempt < 4:
                time.sleep(min(2 ** attempt, 8))
        raise RuntimeError(f"Vercel API request failed after retries: {last_error}")

    def claim(self, claim_id: str):
        return self.post("/api/v1/device/jobs/claim", {
            "claim_request_id": claim_id, "execution_mode": "simulation",
        }, allow_204=True)


class SimulationWorker:
    def __init__(self, api: ApiClient, state_path: Path = STATE_PATH,
                 env_path: Path = ENV_PATH, executor=None, sleeper=None,
                 simulation_time_scale: float = 0.0):
        self.api = api
        self.state_path = Path(state_path)
        self.env_path = Path(env_path)
        self.executor = executor or SimulatedRobotExecutor()
        self.sleeper = sleeper or (lambda _seconds: None)
        self.simulation_time_scale = max(0.0, simulation_time_scale)
        self.safety = SafetyManager()
        self.recovery = RuleBasedRecoveryManager()
        self.order_parser = OrderParser()
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.env_path.exists():
            self.env_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SAMPLE_STATE, self.env_path)
        self.environment = EnvironmentState.model_validate_json(self.env_path.read_text(encoding="utf-8"))
        self.robot = RobotStateManager(self.environment.robot)
        self.inventory = InventoryManager(self.environment.inventory)
        self.local = self._read_local()

    def _read_local(self):
        if self.state_path.exists():
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        return {"claim_request_id": None, "active_job": None, "pending_event": None}

    def _save(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.state_path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.local, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(self.state_path)

    def _event(self, job: dict, event_type: str, payload: dict | None = None):
        pending = self.local.get("pending_event")
        if pending is None:
            pending = {
                "event_id": str(uuid4()), "event_type": event_type,
                "reported_at": now_iso(), "payload": payload or {},
            }
            self.local["pending_event"] = pending
            self._save()
        elif pending["event_type"] != event_type or pending["payload"] != (payload or {}):
            raise RuntimeError("A previous event has an unknown delivery result; refusing a different event.")
        self.api.post(f"/api/v1/device/jobs/{job['runId']}/events", pending)
        self.local["pending_event"] = None
        self._save()

    def _blocking_warning(self, job: dict, code: str, message: str):
        self._event(job, "warning", {"code": code, "message": message, "severity": "critical", "blocking": True})

    def _prepare(self, raw_order: dict):
        order = OrderPayload.model_validate(raw_order)
        supported_supplies = []
        warnings = []
        ignored_supplies = []
        for supply in order.supplies:
            if supply.item == "cup" and supply.size not in SUPPORTED_SIZES:
                warnings.append(f"지원하지 않는 컵 규격({supply.size})은 시뮬레이션에서 제외했습니다.")
                ignored_supplies.append({"item": supply.item, "size": supply.size, "quantity": supply.quantity})
                continue
            # 빨대 등 컵 이외의 물품은 직원이 챙긴다.
            if supply.item != "cup":
                ignored_supplies.append({"item": supply.item, "size": supply.size, "quantity": supply.quantity})
                continue
            supported_supplies.append(supply)
        # Let the established parser create the same typed tasks as the research runtime.
        filtered_order = order.model_copy(update={"supplies": supported_supplies}, deep=True)
        tasks = self.order_parser.parse_order(filtered_order, target="tray_001")
        return order, tasks, warnings, ignored_supplies

    def process(self, job: dict):
        self.local["active_job"] = {"runId": job["runId"], "orderUid": job["orderUid"], "state": "claimed"}
        self._save()
        self._event(job, "received", {"message": "시뮬레이션 실행기가 주문을 받았습니다."})
        self._event(job, "started", {"message": "주문 단위 시뮬레이션을 시작합니다."})
        order, tasks, warnings, ignored_supplies = self._prepare(job["order"])
        for warning in warnings:
            self._event(job, "warning", {"code": "UNSUPPORTED_SUPPLY", "message": warning, "severity": "warning", "blocking": False})
        if not tasks:
            self._event(job, "completed", {"simulation_executed": False, "no_robot_work": True, "ignored_supplies": ignored_supplies, "message": "지원되는 로봇 작업이 없는 주문입니다."})
            self._finish()
            return "completed_no_robot_work"

        safe, reason = self.robot.can_schedule()
        safety_state = {
            "workspace_safe": self.robot.state.workspace_safe and safe,
            "retry_count": 0, "max_retries": 1,
            "remaining_cups": sum(self.inventory.get_available().values()), "cup_reusable": True,
        }
        safety = self.safety.check_state(safety_state)
        if not safe or not safety["allowed"]:
            self._blocking_warning(job, "SAFETY_STOP", reason if not safe else safety["reason"])
            self._finish()
            return "needs_review"

        reserved, shortages = self.inventory.reserve_order(order.orderUid, tasks)
        if not reserved:
            self._blocking_warning(job, "SUPPLY_SHORTAGE", f"재고 부족으로 보류했습니다: {json.dumps(shortages, ensure_ascii=False)}")
            self._finish()
            return "needs_review"

        self.local["active_job"]["state"] = "running"
        self._save()
        total = len(tasks)
        for index, task in enumerate(tasks, start=1):
            attempt = 0
            while True:
                task.status = "running"
                self.robot.state.status = "running"
                self.robot.state.current_task_id = task.task_id
                self.robot.state.current_order_uid = str(order.orderUid)
                self._event(job, "progress", {
                    "step_id": task.item, "step_label": f"{task.size + ' ' if task.size else ''}컵 준비",
                    "state": "in_progress", "progress": round((index - 0.5) / total * 100), "simulation_executed": True,
                })
                if self.simulation_time_scale:
                    self.sleeper(CostCalculator.PROCESSING_TIMES[task.object_id] * self.simulation_time_scale)
                result = self.executor.execute(task)
                if result.status == "success":
                    self.inventory.consume_reserved(order.orderUid, task.object_id)
                    self._persist_environment()
                    task.status = "completed"
                    self.robot.state.status = "idle"
                    self.robot.state.current_task_id = None
                    self.robot.state.current_order_uid = None
                    self._event(job, "progress", {
                        "step_id": task.item, "step_label": f"{task.size + ' ' if task.size else ''}컵 준비",
                        "state": "completed", "progress": round(index / total * 100), "simulation_executed": True,
                    })
                    break

                task.status = "failed"
                self.robot.state.status = "paused"
                if result.object_consumed and not result.object_reusable:
                    self.inventory.consume_reserved(order.orderUid, task.object_id)
                decision = self.recovery.decide(task, result, self.robot, self.inventory)
                # Even if an upstream implementation changes, never permit an AI path in the worker.
                if decision.get("jev_called"):
                    raise RuntimeError("JEV is disabled in the simulator worker.")
                action = decision.get("action")
                if action == "retry_pick" and attempt < task.max_retries:
                    attempt += 1
                    task.retry_count = attempt
                    task.status = "pending"
                    self.robot.state.status = "idle"
                    continue
                if action == "replace_object":
                    ok, _ = self.inventory.reserve_replacement(order.orderUid, task.object_id, [task])
                    if ok:
                        task.status = "pending"
                        self.robot.state.status = "idle"
                        continue
                    reason = "대체 재고가 없어 주문을 보류했습니다."
                else:
                    if result.object_consumed and not result.object_reusable:
                        reason = f"동일 규격({task.object_id})의 대체 재고가 없어 주문을 보류했습니다."
                    elif task.retry_count >= task.max_retries:
                        reason = "재시도 횟수를 초과해 직원 확인이 필요합니다."
                    elif result.failure_type in {"workspace_unsafe", "robot_error"}:
                        reason = "안전 또는 로봇 상태를 확인할 수 없어 즉시 중단했습니다."
                    else:
                        reason = result.message or "자동 복구 조건을 만족하지 않아 직원 확인이 필요합니다."
                self._blocking_warning(job, "EXECUTION_REVIEW", reason)
                self.inventory.release_order(order.orderUid)
                self._finish()
                return "needs_review"

        self.inventory.release_order(order.orderUid)
        self._event(job, "completed", {"simulation_executed": True, "task_count": total, "ignored_supplies": ignored_supplies})
        self._finish()
        return "completed"

    def _finish(self):
        self.local["active_job"] = None
        self.local["claim_request_id"] = None
        self.local["pending_event"] = None
        self._save()
        self._persist_environment()

    def _persist_environment(self):
        self.environment.inventory.stock = self.inventory.stock
        temporary = self.env_path.with_suffix(".tmp")
        temporary.write_text(self.environment.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(self.env_path)

    def _closed_state(self, run_id: str):
        """Return the server's final state for a run, or None while it is still open."""
        state = self.api.get(f"/api/v1/device/jobs/{run_id}")["state"]
        return state if state in CLOSED_STATES else None

    def run_once(self):
        if self.local.get("active_job"):
            active = self.local["active_job"]
            recovery_job = {"runId": active["runId"]}
            # A closed run rejects further events, so only the local record is left to clear.
            closed = self._closed_state(active["runId"])
            if closed is None and self.local.get("pending_event"):
                pending = self.local["pending_event"]
                self._event(recovery_job, pending["event_type"], pending["payload"])
                closed = self._closed_state(active["runId"])
            if closed:
                self._finish()
                return closed
            self._blocking_warning(recovery_job, "UNCERTAIN_EXECUTION", "실행 결과가 불명확해 자동 재실행을 중단했습니다. 직원 확인이 필요합니다.")
            self._finish()
            return "needs_review"
        claim_id = self.local.get("claim_request_id") or str(uuid4())
        self.local["claim_request_id"] = claim_id
        self._save()
        job = self.api.claim(claim_id)
        if job is None:
            self.local["claim_request_id"] = None
            self._save()
            return None
        # Persist ownership before any state transition; if process dies, never silently claim another order.
        self.local["active_job"] = {"runId": job["runId"], "orderUid": job["orderUid"], "state": "claimed"}
        self._save()
        return self.process(job)


def main():
    required = ("PREBOT_API_BASE_URL", "JETSON_DEVICE_TOKEN", "VERCEL_AUTOMATION_BYPASS_SECRET")
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise SystemExit("Missing environment variables: " + ", ".join(missing))
    api = ApiClient(os.environ["PREBOT_API_BASE_URL"], os.environ["JETSON_DEVICE_TOKEN"], os.environ["VERCEL_AUTOMATION_BYPASS_SECRET"])
    worker = SimulationWorker(
        api,
        sleeper=time.sleep,
        simulation_time_scale=float(os.getenv("PREBOT_SIMULATION_TIME_SCALE", "0.1")),
    )
    once = os.getenv("PREBOT_WORKER_ONCE", "0") == "1"
    while True:
        result = worker.run_once()
        if result is None:
            if once:
                return
            time.sleep(2)
        elif once:
            return
        else:
            time.sleep(1)


if __name__ == "__main__":
    main()
