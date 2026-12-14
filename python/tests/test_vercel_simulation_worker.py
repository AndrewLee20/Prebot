import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from uuid import uuid4

import requests

from integration.worker import ApiClient, SimulationWorker
from executor.simulated_executor import SimulatedRobotExecutor


def sample_order(supplies):
    uid = str(uuid4())
    return {
        "schemaVersion": 1, "orderUid": uid, "orderId": 17,
        "orderDate": "2026-12-04", "orderTime": "12:00:00", "orderType": "takeout",
        "supplies": supplies,
        "items": [{"menu": "Americano", "temperature": "ICE", "size": "Tall", "quantity": 1}],
    }


class FakeApi:
    def __init__(self):
        self.events = []
        self.fail_once = False

    def post(self, path, body):
        if self.fail_once:
            self.fail_once = False
            raise OSError("simulated connection drop")
        self.events.append((path, body.copy()))
        return {"state": "accepted"}

    def get(self, path):
        return {"state": "running"}


def http_error(status):
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(f"{status}", response=response)


class FakeServer:
    """One run with the same event rules as the device API (events.ts)."""

    ALLOWED = {
        "received": {"claimed"}, "started": {"received"}, "completed": {"running"},
        "failed": {"claimed", "received", "running"}, "progress": {"running"},
        "warning": {"claimed", "received", "running"},
    }

    def __init__(self, state, accepted_event_ids=()):
        self.state = state
        self.accepted = set(accepted_event_ids)
        self.sent = []

    def get(self, path):
        if self.state is None:
            raise http_error(404)
        return {"state": self.state}

    def post(self, path, body):
        if self.state is None:
            raise http_error(404)
        if body["event_id"] in self.accepted:
            return {"state": self.state, "duplicate": True}
        kind = body["event_type"]
        if self.state not in self.ALLOWED[kind]:
            raise http_error(409)
        self.accepted.add(body["event_id"])
        self.sent.append(kind)
        self.state = {"received": "received", "started": "running", "completed": "completed", "failed": "failed"}.get(kind, self.state)
        if kind == "warning" and body["payload"].get("blocking"):
            self.state = "needs_review"
        return {"state": self.state}


class WorkerTests(unittest.TestCase):
    def make_worker(self, executor=None, stock=None, safe=True):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        env = json.loads((Path(__file__).resolve().parents[1] / "data/robot_state.json").read_text())
        env["robot"]["workspace_safe"] = safe
        if stock is not None:
            env["inventory"]["stock"] = {"cup_S": stock, "cup_Tall": stock, "cup_Venti": stock, "straw": stock}
        env_file = root / "environment.json"
        env_file.write_text(json.dumps(env))
        api = FakeApi()
        worker = SimulationWorker(api, root / "worker.json", env_file, executor=executor)
        return worker, api

    def job(self, order):
        return {"runId": str(uuid4()), "orderUid": order["orderUid"], "order": order}

    def test_supported_supplies_complete_as_simulation(self):
        worker, api = self.make_worker()
        order = sample_order([{"item": "cup", "size": "Tall", "quantity": 1}, {"item": "straw", "quantity": 1}, {"item": "lid", "size": "Tall", "quantity": 1}])
        self.assertEqual(worker.process(self.job(order)), "completed")
        payloads = [entry[1] for entry in api.events]
        self.assertTrue(any(p["event_type"] == "progress" and p["payload"].get("simulation_executed") for p in payloads))
        self.assertTrue(any(p["event_type"] == "completed" and p["payload"].get("simulation_executed") for p in payloads))
        progress = [p for _, p in api.events if p["event_type"] == "progress"]
        self.assertEqual(sum(1 for p in progress if p["payload"]["state"] == "in_progress"), 1)
        self.assertEqual(sum(1 for p in progress if p["payload"]["state"] == "completed"), 1)
        self.assertEqual({p["payload"]["step_id"] for p in progress}, {"cup"})

    def test_unsupported_cup_and_non_robot_supplies_are_reported_but_ignored(self):
        worker, api = self.make_worker()
        order = sample_order([{"item": "cup", "size": "BASIC", "quantity": 1}, {"item": "fork", "quantity": 1}])
        self.assertEqual(worker.process(self.job(order)), "completed_no_robot_work")
        warnings = [p for _, p in api.events if p["event_type"] == "warning"]
        self.assertEqual(len(warnings), 1)
        self.assertFalse([p for _, p in api.events if p["event_type"] == "progress"])

    def test_straw_is_left_for_staff_and_never_holds_an_order(self):
        worker, api = self.make_worker(stock=1)
        worker.inventory.stock["straw"] = 0
        order = sample_order([{"item": "cup", "size": "Tall", "quantity": 1}, {"item": "straw", "quantity": 1}])
        self.assertEqual(worker.process(self.job(order)), "completed")
        completed = next(p for _, p in api.events if p["event_type"] == "completed")
        self.assertIn({"item": "straw", "size": None, "quantity": 1}, completed["payload"]["ignored_supplies"])

    def test_inventory_shortage_holds_order_without_simulation(self):
        worker, api = self.make_worker(stock=0)
        order = sample_order([{"item": "cup", "size": "Tall", "quantity": 1}])
        self.assertEqual(worker.process(self.job(order)), "needs_review")
        warning = next(p for _, p in api.events if p["event_type"] == "warning")
        self.assertTrue(warning["payload"]["blocking"])
        self.assertEqual(sum(1 for _, p in api.events if p["event_type"] == "progress"), 0)

    def test_unsafe_workspace_stops_before_execution(self):
        worker, api = self.make_worker(safe=False)
        order = sample_order([{"item": "cup", "size": "Tall", "quantity": 1}])
        self.assertEqual(worker.process(self.job(order)), "needs_review")
        warning = next(p for _, p in api.events if p["event_type"] == "warning")
        self.assertEqual(warning["payload"]["code"], "SAFETY_STOP")
        self.assertEqual(sum(1 for _, p in api.events if p["event_type"] == "progress"), 0)

    def test_retryable_pick_failure_retries_without_jev(self):
        order = sample_order([{"item": "cup", "size": "Tall", "quantity": 1}])
        task_id = f"{order['orderUid']}_task001"
        executor = SimulatedRobotExecutor(failure_scenarios={task_id: [{"failure_type": "pick_failed", "object_consumed": False, "object_reusable": True}]})
        worker, api = self.make_worker(executor=executor)
        self.assertEqual(worker.process(self.job(order)), "completed")
        self.assertEqual(executor.execution_attempts[task_id], 2)
        self.assertEqual(worker.recovery.__class__.__name__, "RuleBasedRecoveryManager")

    def test_replacement_requires_same_size_stock_and_holds_if_empty(self):
        order = sample_order([{"item": "cup", "size": "Tall", "quantity": 1}])
        task_id = f"{order['orderUid']}_task001"
        executor = SimulatedRobotExecutor(failure_scenarios={task_id: [{"failure_type": "object_damaged", "object_consumed": True, "object_reusable": False}]})
        worker, api = self.make_worker(executor=executor, stock=1)
        self.assertEqual(worker.process(self.job(order)), "needs_review")
        self.assertEqual(next(p for _, p in api.events if p["event_type"] == "warning")["payload"]["code"], "EXECUTION_REVIEW")

    def test_same_size_replacement_runs_and_consumes_replacement(self):
        order = sample_order([{"item": "cup", "size": "Tall", "quantity": 1}])
        task_id = f"{order['orderUid']}_task001"
        executor = SimulatedRobotExecutor(failure_scenarios={task_id: [{"failure_type": "object_damaged", "object_consumed": True, "object_reusable": False}]})
        worker, api = self.make_worker(executor=executor, stock=2)
        self.assertEqual(worker.process(self.job(order)), "completed")
        self.assertEqual(worker.inventory.stock["cup_Tall"], 0)
        self.assertEqual(executor.execution_attempts[task_id], 2)

    def test_claim_network_retry_reuses_same_request_id_and_simulation_mode(self):
        class Response:
            status_code = 204

        class Session:
            def __init__(self):
                self.calls = []

            def post(self, url, headers, data, timeout):
                self.calls.append(json.loads(data))
                if len(self.calls) == 1:
                    raise requests.ConnectionError("timeout after request send")
                return Response()

        session = Session()
        client = ApiClient("https://example.invalid", "token", "bypass", session=session)
        with patch("integration.worker.time.sleep"):
            self.assertIsNone(client.claim("claim-id"))
        self.assertEqual(session.calls, [
            {"claim_request_id": "claim-id", "execution_mode": "simulation"},
            {"claim_request_id": "claim-id", "execution_mode": "simulation"},
        ])

    def test_event_retry_reuses_persisted_event_id_and_payload(self):
        worker, api = self.make_worker()
        job = self.job(sample_order([{"item": "cup", "size": "S", "quantity": 1}]))
        api.fail_once = True
        with self.assertRaises(OSError):
            worker._event(job, "received", {"message": "same"})
        event_id = worker.local["pending_event"]["event_id"]
        worker._event(job, "received", {"message": "same"})
        self.assertEqual(api.events[-1][1]["event_id"], event_id)

    def test_uncertain_restart_is_held_instead_of_reexecuted(self):
        worker, api = self.make_worker()
        worker.local["active_job"] = {"runId": "run-uncertain", "orderUid": str(uuid4()), "state": "running"}
        worker._save()
        self.assertEqual(worker.run_once(), "needs_review")
        warning = next(p for _, p in api.events if p["event_type"] == "warning")
        self.assertEqual(warning["payload"]["code"], "UNCERTAIN_EXECUTION")
        self.assertIsNone(worker.local["active_job"])

    def restart(self, server, pending=None):
        worker, _ = self.make_worker()
        worker.api = server
        worker.local = {
            "claim_request_id": str(uuid4()),
            "active_job": {"runId": "run-1", "orderUid": str(uuid4()), "state": "running"},
            "pending_event": pending,
        }
        worker._save()
        return worker

    def pending(self, event_type, payload=None):
        return {"event_id": str(uuid4()), "event_type": event_type,
                "reported_at": "2026-12-14T00:00:00.000Z", "payload": payload or {}}

    def assert_cleared(self, worker):
        saved = json.loads(worker.state_path.read_text())
        self.assertEqual(saved, {"claim_request_id": None, "active_job": None, "pending_event": None})

    def test_restart_clears_local_job_when_server_already_completed(self):
        server = FakeServer("completed")
        worker = self.restart(server)
        self.assertEqual(worker.run_once(), "completed")
        self.assertEqual(server.sent, [])
        self.assert_cleared(worker)

    def test_restart_after_lost_completed_reply_clears_without_new_events(self):
        pending = self.pending("completed")
        server = FakeServer("completed", [pending["event_id"]])
        worker = self.restart(server, pending)
        self.assertEqual(worker.run_once(), "completed")
        self.assertEqual(server.sent, [])
        self.assert_cleared(worker)

    def test_restart_delivers_unsent_completed_and_does_not_hold_it(self):
        server = FakeServer("running")
        worker = self.restart(server, self.pending("completed"))
        self.assertEqual(worker.run_once(), "completed")
        self.assertEqual(server.sent, ["completed"])
        self.assert_cleared(worker)

    def test_restart_after_accepted_hold_clears_local_job(self):
        server = FakeServer("needs_review")
        worker = self.restart(server)
        self.assertEqual(worker.run_once(), "needs_review")
        self.assertEqual(server.sent, [])
        self.assert_cleared(worker)

    def test_restart_keeps_local_job_when_server_does_not_know_the_run(self):
        server = FakeServer(None)
        worker = self.restart(server)
        with self.assertRaises(requests.HTTPError):
            worker.run_once()
        self.assertIsNotNone(json.loads(worker.state_path.read_text())["active_job"])


if __name__ == "__main__":
    unittest.main()
