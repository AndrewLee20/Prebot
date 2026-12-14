
import time

from core.replanning_optimization import (
    ReplanningOptimizationMixin
)
from core.runtime_manager import RuntimeManager
from core.event_manager import RuntimeEvent
from evaluation.scenarios import build_scenario


class BenchmarkRuntime(RuntimeManager):

    TRAY_COLLECTION_DELAY = 5.0

    def execute_order(self, order_uid, tray_id):

        success = super().execute_order(
            order_uid,
            tray_id
        )

        # 주문 완료 후 가상의 직원 수거 이벤트 생성
        if (
            success
            and self.get_order_status(order_uid) == "completed"
        ):

            self.event_manager.submit(
                RuntimeEvent(
                    event_id=f"collect_{order_uid}",
                    event_type="tray_released",
                    at_sec=(
                        self.elapsed_sec
                        + self.TRAY_COLLECTION_DELAY
                    ),
                    payload={
                        "order_uid": order_uid,
                        "tray_id": tray_id
                    }
                )
            )

        return success


class OptimizedBenchmarkRuntime(
    ReplanningOptimizationMixin,
    BenchmarkRuntime
):

    pass


class BenchmarkRunner:

    STRATEGIES = (
        "fifo",
        "sjf",
        "ai"
    )

    def __init__(self, optimized=False):

        self.optimized = optimized

        self.runtime_version = (
            "optimized_v2"
            if optimized
            else "legacy_v1"
        )

        self.runtime_class = (
            OptimizedBenchmarkRuntime
            if optimized
            else BenchmarkRuntime
        )

    # ==========================================
    # 1. AI 성능 지표 수집
    # ==========================================

    def collect_ai_metrics(self, report):

        llm_calls = 0
        llm_failed_calls = 0

        llm_latency_ms = 0.0

        llm_input_tokens = 0
        llm_output_tokens = 0

        jev_strategy_calls = 0
        jev_recovery_calls = 0

        jev_failed_calls = 0

        jev_latency_ms = 0.0

        jev_input_tokens = 0
        jev_output_tokens = 0

        # LLM 및 JEV 스케줄링 판단 기록
        for planning in report["planning_history"]:

            if planning.get("llm_status") == "failed":

                llm_failed_calls += 1

            metadata = planning.get("llm_metadata")

            if metadata:

                llm_calls += 1

                llm_latency_ms += metadata.get(
                    "latency_ms", 0
                )

                usage = metadata.get("usage") or {}

                llm_input_tokens += usage.get(
                    "input_tokens", 0
                )

                llm_output_tokens += usage.get(
                    "output_tokens", 0
                )

            selection = planning.get("selection") or {}

            if selection.get("jev_called"):

                jev_strategy_calls += 1

            if (
                selection.get("selection_method")
                == "fallback"
            ):

                jev_failed_calls += 1

            jev_result = selection.get("jev_result")

            if jev_result:

                jev_latency_ms += jev_result.get(
                    "latency_ms", 0
                )

                usage = jev_result.get("usage") or {}

                jev_input_tokens += usage.get(
                    "input_tokens", 0
                )

                jev_output_tokens += usage.get(
                    "output_tokens", 0
                )

        # JEV 실패 복구 판단 기록
        for execution in report["execution_history"]:

            recovery_history = execution["report"].get(
                "recovery_history",
                []
            )

            for recovery in recovery_history:

                if recovery.get("jev_called"):

                    jev_recovery_calls += 1

                if (
                    recovery.get("decision_method")
                    == "fallback"
                ):

                    jev_failed_calls += 1

                jev_result = recovery.get("jev_result")

                if jev_result:

                    jev_latency_ms += jev_result.get(
                        "latency_ms", 0
                    )

                    usage = jev_result.get("usage") or {}

                    jev_input_tokens += usage.get(
                        "input_tokens", 0
                    )

                    jev_output_tokens += usage.get(
                        "output_tokens", 0
                    )

        return {
            "llm_calls":
                llm_calls,

            "llm_failed_calls":
                llm_failed_calls,

            "llm_latency_ms":
                round(llm_latency_ms, 2),

            "llm_input_tokens":
                llm_input_tokens,

            "llm_output_tokens":
                llm_output_tokens,

            "llm_total_tokens":
                llm_input_tokens + llm_output_tokens,

            "jev_strategy_calls":
                jev_strategy_calls,

            "jev_recovery_calls":
                jev_recovery_calls,

            "jev_total_calls":
                jev_strategy_calls + jev_recovery_calls,

            "jev_failed_calls":
                jev_failed_calls,

            "jev_latency_ms":
                round(jev_latency_ms, 2),

            "jev_input_tokens":
                jev_input_tokens,

            "jev_output_tokens":
                jev_output_tokens,

            "jev_total_tokens":
                jev_input_tokens + jev_output_tokens,

            "total_ai_latency_ms": round(
                llm_latency_ms + jev_latency_ms,
                2
            )
        }

    # ==========================================
    # 2. 전체 실행 결과 평가
    # ==========================================

    def evaluate(self, report):

        summary = report["summary"]
        inventory = report["inventory"]
        tasks = report["tasks"]

        completed_tasks = [
            task
            for task in tasks
            if task["status"] == "completed"
        ]

        completed_ids = [
            task["task_id"]
            for task in completed_tasks
        ]

        successful_task_ids = []

        attempts = []

        human_interventions = 0
        replacement_count = 0
        retry_attempts = 0

        for execution in report["execution_history"]:

            execution_report = execution["report"]

            execution_summary = execution_report["summary"]

            human_interventions += execution_summary.get(
                "human_interventions", 0
            )

            replacement_count += execution_summary.get(
                "replacement_count", 0
            )

            retry_attempts += execution_summary.get(
                "retry_attempts", 0
            )

            attempts.extend(
                execution_report["execution_results"]
            )

            for event in execution_report["events"]:

                if event["event_type"] == "task_completed":

                    successful_task_ids.append(
                        event["task_id"]
                    )

        # 중복 완료 방지 검사
        duplicate_completions = (
            len(successful_task_ids)
            - len(set(successful_task_ids))
        )

        # 완료 및 미완료 주문 집계
        robot_orders = [
            order
            for order in report["orders"]
            if order["total_tasks"] > 0
        ]

        completed_orders = [
            order
            for order in robot_orders
            if order["status"] == "completed"
        ]

        unfinished_orders = [
            order
            for order in robot_orders
            if order["status"] != "completed"
        ]

        last_completion_sec = max(
            (
                order["completed_at_sec"]
                for order in completed_orders
            ),
            default=0.0
        )

        total_elapsed_sec = summary["total_elapsed_sec"]

        # 미완료 주문의 현재까지 관측 대기 시간
        observed_waiting_times = []

        for order in robot_orders:

            completed_at = order["completed_at_sec"]

            end_time = (
                completed_at
                if completed_at is not None
                else total_elapsed_sec
            )

            observed_waiting_times.append(
                end_time - order["arrival_sec"]
            )

        # ======================================
        # 재고 무결성 검사
        # ======================================

        initial_inventory = report[
            "initial_inventory"
        ]["stock"]

        expected_stock = initial_inventory.copy()

        for event in report["external_event_history"]:

            if (
                event["event_type"] == "inventory_restocked"
                and event["status"] == "applied"
            ):

                payload = event["payload"]

                expected_stock[
                    payload["object_id"]
                ] += payload["quantity"]

        tasks_by_id = {
            task["task_id"]: task
            for task in tasks
        }

        wasted_objects = 0

        for attempt in attempts:

            if attempt["object_consumed"]:

                task = tasks_by_id[
                    attempt["task_id"]
                ]

                object_id = (
                    f"cup_{task['size']}"
                    if task["item"] == "cup"
                    else "straw"
                )

                expected_stock[object_id] -= 1

                if attempt["status"] == "failure":

                    wasted_objects += 1

        inventory_consistent = (
            expected_stock == inventory["stock"]
        )

        negative_inventory = sum(
            quantity < 0

            for key in (
                "stock",
                "reserved",
                "available"
            )

            for quantity in inventory[key].values()
        )

        # 시간당 처리 주문 수
        throughput = (
            len(completed_orders)
            * 3600
            / last_completion_sec

            if last_completion_sec > 0
            else None
        )

        return {
            "status":
                report["status"],

            "total_orders":
                len(robot_orders),

            "completed_orders":
                len(completed_orders),

            "unfinished_orders":
                len(unfinished_orders),

            "total_tasks":
                summary["total_tasks"],

            "completed_tasks":
                summary["completed_tasks"],

            "order_completion_rate":
                summary["order_completion_rate"],

            "task_completion_rate":
                summary["task_completion_rate"],

            "average_customer_wait_sec":
                summary["average_customer_wait_sec"],

            "max_customer_wait_sec":
                summary["max_customer_wait_sec"],

            "average_observed_wait_sec": round(
                sum(observed_waiting_times)
                / len(observed_waiting_times),
                2
            ) if observed_waiting_times else None,

            "max_observed_wait_sec": max(
                observed_waiting_times,
                default=None
            ),

            "total_elapsed_sec":
                total_elapsed_sec,

            "last_completion_sec":
                last_completion_sec,

            "robot_busy_sec":
                summary["robot_busy_sec"],

            "robot_idle_sec":
                summary["robot_idle_sec"],

            "throughput_per_hour":
                round(throughput, 2)
                if throughput is not None
                else None,

            "execution_attempts":
                len(attempts),

            "failure_events":
                summary["failure_events"],

            "attempt_success_rate": round(
                sum(
                    attempt["status"] == "success"
                    for attempt in attempts
                )
                / len(attempts),
                4
            ) if attempts else None,

            "recovered_tasks":
                summary["recovered_tasks"],

            "recovery_success_rate":
                summary["recovery_success_rate"],

            "reactivated_orders":
                summary["reactivated_orders"],

            "human_interventions":
                human_interventions,

            "replacement_count":
                replacement_count,

            "in_session_retry_attempts":
                retry_attempts,

            "wasted_objects":
                wasted_objects,

            "duplicate_completions":
                duplicate_completions,

            "completed_id_consistent": (
                set(completed_ids)
                == set(successful_task_ids)

                and len(completed_ids)
                == len(set(completed_ids))
            ),

            "inventory_consistent":
                inventory_consistent,

            "negative_inventory_count":
                negative_inventory,

            "remaining_reserved": sum(
                inventory["reserved"].values()
            ),

            "physical_execution_authorized":
                report["execution_authorized"],

            # ==================================
            # 최적화 관련 평가 지표
            # ==================================

            "plan_cache_hits":
                summary.get(
                    "plan_cache_hits",
                    0
                ),

            "fresh_planning_rounds":
                summary.get(
                    "fresh_planning_rounds",
                    len(report["planning_history"])
                ),

            "plan_cache_invalidations":
                summary.get(
                    "plan_cache_invalidations",
                    0
                ),

            "plan_cache_hit_rate":
                summary.get(
                    "plan_cache_hit_rate",
                    None
                ),

            # AI 성능 지표
            **self.collect_ai_metrics(report)
        }

    # ==========================================
    # 3. 개별 벤치마크 실행
    # ==========================================

    def run_one(self, scenario_name, strategy):

        if strategy not in self.STRATEGIES:

            raise ValueError(
                "Unknown strategy."
            )

        scenario = build_scenario(
            scenario_name
        )

        # 최적화는 AI 전략에만 적용
        use_optimized = (
            self.optimized
            and strategy == "ai"
        )

        runtime_class = (
            self.runtime_class
            if use_optimized
            else BenchmarkRuntime
        )

        runtime_version = (
            "optimized_v2"
            if use_optimized
            else "legacy_v1"
        )

        runtime = runtime_class(
            robot_manager=scenario["robot_manager"],
            inventory=scenario["inventory"],
            executor=scenario["executor"],
            event_manager=scenario["event_manager"],
            strategy=strategy
        )

        for order in scenario["orders"]:

            runtime.register_order(
                order,

                scenario["arrival_times"][
                    str(order.orderUid)
                ]
            )

        start_time = time.perf_counter()

        report = runtime.run()

        report["initial_inventory"] = (
            scenario["initial_inventory"]
        )

        report["scenario"] = scenario_name

        report["runtime_version"] = runtime_version

        report["wall_clock_ms"] = round(
            (
                time.perf_counter()
                - start_time
            ) * 1000,
            2
        )

        metrics = self.evaluate(report)

        metrics["wall_clock_ms"] = (
            report["wall_clock_ms"]
        )

        return {
            "scenario":
                scenario_name,

            "strategy":
                strategy,

            "runtime_version":
                runtime_version,

            "metrics":
                metrics,

            "report":
                report
        }
