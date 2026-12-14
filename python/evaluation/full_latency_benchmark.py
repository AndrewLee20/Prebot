
import time

from core.recovery_latency import (
    RecoveryLatencyMixin
)

from evaluation.latency_benchmark import (
    LatencyBenchmarkRunner,
    LatencyAwareBenchmarkRuntime,
    LatencyAwareOptimizedRuntime
)

from evaluation.scenarios import build_scenario


class FullLatencyBenchmarkRuntime(
    RecoveryLatencyMixin,
    LatencyAwareBenchmarkRuntime
):

    pass


class FullLatencyOptimizedRuntime(
    RecoveryLatencyMixin,
    LatencyAwareOptimizedRuntime
):

    pass


class FullLatencyBenchmarkRunner(
    LatencyBenchmarkRunner
):

    def __init__(self, optimized=True):

        super().__init__(
            optimized=optimized
        )

        self.time_model = (
            "latency_aware_full_v2"
        )

    # ==========================================
    # 1. 전체 시간 모델 평가
    # ==========================================

    def evaluate(self, report):

        metrics = super().evaluate(report)

        summary = report["summary"]

        total_elapsed = (
            summary["total_elapsed_sec"]
        )

        recovery_time = (
            summary["recovery_decision_time_sec"]
        )

        total_decision_time = (
            summary["total_decision_time_sec"]
        )

        metrics.update({

            "recovery_decision_time_sec":
                recovery_time,

            "recovery_decision_count":
                summary["recovery_decision_count"],

            "total_decision_time_sec":
                total_decision_time,

            "recovery_latency_included":
                True,

            "planning_latency_included":
                True,

            "recovery_time_ratio": round(
                recovery_time / total_elapsed,
                6
            ) if total_elapsed > 0 else None,

            "total_decision_time_ratio": round(
                total_decision_time / total_elapsed,
                6
            ) if total_elapsed > 0 else None
        })

        return metrics

    # ==========================================
    # 2. 개별 벤치마크 실행
    # ==========================================

    def run_one(self, scenario_name, strategy):

        if strategy not in self.STRATEGIES:

            raise ValueError(
                "Unknown strategy."
            )

        scenario = build_scenario(
            scenario_name
        )

        use_optimized = (
            self.optimized
            and strategy == "ai"
        )

        runtime_class = (
            FullLatencyOptimizedRuntime
            if use_optimized
            else FullLatencyBenchmarkRuntime
        )

        runtime_version = (
            "optimized_v2"
            if use_optimized
            else "legacy_v1"
        )

        runtime = runtime_class(

            robot_manager=
                scenario["robot_manager"],

            inventory=
                scenario["inventory"],

            executor=
                scenario["executor"],

            event_manager=
                scenario["event_manager"],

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

        report["runtime_version"] = (
            runtime_version
        )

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

            "time_model":
                self.time_model,

            "metrics":
                metrics,

            "report":
                report
        }
