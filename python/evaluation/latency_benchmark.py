
import time

from core.latency_aware_runtime import (
    LatencyAwareRuntimeMixin
)

from evaluation.benchmark_runner import (
    BenchmarkRunner,
    BenchmarkRuntime,
    OptimizedBenchmarkRuntime
)

from evaluation.scenarios import build_scenario


# ==============================================
# Legacy Runtime + Latency-aware Simulation
# ==============================================

class LatencyAwareBenchmarkRuntime(
    LatencyAwareRuntimeMixin,
    BenchmarkRuntime
):

    pass


# ==============================================
# Optimized Runtime + Latency-aware Simulation
# ==============================================

class LatencyAwareOptimizedRuntime(
    LatencyAwareRuntimeMixin,
    OptimizedBenchmarkRuntime
):

    pass


# ==============================================
# Latency-aware Benchmark Runner
# ==============================================

class LatencyBenchmarkRunner(BenchmarkRunner):

    def __init__(self, optimized=True):

        super().__init__(
            optimized=optimized
        )

        self.time_model = (
            "latency_aware_planning_v1"
        )

    # ==========================================
    # 1. 새로운 평가 지표 추가
    # ==========================================

    def evaluate(self, report):

        metrics = super().evaluate(
            report
        )

        summary = report["summary"]

        total_elapsed_sec = (
            summary["total_elapsed_sec"]
        )

        planning_time_sec = (
            summary["planning_time_sec"]
        )

        robot_busy_sec = (
            summary["robot_busy_sec"]
        )

        metrics.update({

            "planning_time_sec":
                planning_time_sec,

            "discarded_plans":
                summary["discarded_plans"],

            "planning_decisions":
                summary["planning_decisions"],

            "time_accounting_error_sec":
                summary["time_accounting_error_sec"],

            "time_accounting_consistent":
                summary["time_accounting_consistent"],

            "planning_latency_included":
                True,

            "recovery_latency_included":
                False,

            "planning_time_ratio": round(

                planning_time_sec
                / total_elapsed_sec,

                6

            ) if total_elapsed_sec > 0 else None,

            "robot_utilization": round(

                robot_busy_sec
                / total_elapsed_sec,

                6

            ) if total_elapsed_sec > 0 else None
        })

        return metrics

    # ==========================================
    # 2. 벤치마크 실행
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

            LatencyAwareOptimizedRuntime

            if use_optimized

            else LatencyAwareBenchmarkRuntime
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

        report["scenario"] = (
            scenario_name
        )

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

        metrics = self.evaluate(
            report
        )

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
