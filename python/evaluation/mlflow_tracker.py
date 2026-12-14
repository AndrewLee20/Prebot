
import math
import platform

import mlflow

from planner.cost_calculator import CostCalculator
from evaluation.benchmark_runner import BenchmarkRuntime


class MLflowTracker:

    def __init__(
        self,
        tracking_uri="http://127.0.0.1:5000",
        experiment_name="Prebot-Scheduling-Benchmark"
    ):

        self.tracking_uri = tracking_uri

        self.experiment_name = experiment_name

        mlflow.set_tracking_uri(
            tracking_uri
        )

        self.experiment = mlflow.set_experiment(
            experiment_name
        )

    # ==========================================
    # 1. 실험 파라미터 생성
    # ==========================================

    def build_parameters(
        self,
        scenario,
        strategy,
        repeat,
        batch_id
    ):

        calculator = CostCalculator()

        return {
            "project":
                "Prebot",

            "scenario":
                scenario,

            "strategy":
                strategy,

            "repeat":
                repeat,

            "benchmark_batch_id":
                batch_id,

            "simulation_mode":
                True,

            "scheduling_mode":
                "order_level_non_preemptive",

            "recovery_policy": (
                "jev"
                if strategy == "ai"
                else "rule_based"
            ),

            "cup_S_processing_sec":
                calculator.PROCESSING_TIMES["cup_S"],

            "cup_Tall_processing_sec":
                calculator.PROCESSING_TIMES["cup_Tall"],

            "cup_Venti_processing_sec":
                calculator.PROCESSING_TIMES["cup_Venti"],

            "straw_processing_sec":
                calculator.PROCESSING_TIMES["straw"],

            "item_switch_cost_sec":
                calculator.ITEM_SWITCH_COST,

            "tray_switch_cost_sec":
                calculator.TRAY_SWITCH_COST,

            "tray_collection_delay_sec":
                BenchmarkRuntime.TRAY_COLLECTION_DELAY,

            "python_version":
                platform.python_version(),

            "platform":
                platform.system(),

            "architecture":
                platform.machine(),

            "mlflow_version":
                mlflow.__version__,

            "api_latency_in_simulated_time":
                False
        }

    # ==========================================
    # 2. 성능 지표 생성
    # ==========================================

    def build_metrics(self, result):

        metrics = {}

        for key, value in result["metrics"].items():

            # None은 MLflow에 기록하지 않음
            if value is None:

                continue

            # Boolean을 숫자로 변환
            if isinstance(value, bool):

                metrics[key] = int(value)

            elif isinstance(value, (int, float)):

                if math.isfinite(value):

                    metrics[key] = value

        original = result["metrics"]

        # 전체 무결성 검증 결과
        metrics["integrity_passed"] = int(
            original["inventory_consistent"]

            and original["completed_id_consistent"]

            and original["duplicate_completions"] == 0

            and original["negative_inventory_count"] == 0

            and not original[
                "physical_execution_authorized"
            ]
        )

        return metrics

    # ==========================================
    # 3. 실험 태그 생성
    # ==========================================

    def build_tags(self, result):

        metrics = result["metrics"]

        expected_status = (
            "halted"

            if result["scenario"] == "unsafe_workspace"

            else "completed"
        )

        return {
            "runtime_status":
                metrics["status"],

            "expected_status":
                expected_status,

            "expected_status_matched":
                str(
                    metrics["status"]
                    == expected_status
                ),

            "inventory_consistent":
                str(
                    metrics["inventory_consistent"]
                ),

            "simulation_mode":
                "true",

            "runtime_version":
                result.get(
                    "runtime_version",
                    "legacy_v1"
                ),

            "evaluation_type":
                "scheduling_and_recovery_benchmark"
        }

    # ==========================================
    # 4. MLflow 실험 결과 기록
    # ==========================================

    def log_result(
        self,
        result,
        repeat,
        batch_id
    ):

        scenario = result["scenario"]

        strategy = result["strategy"]

        report = result["report"]

        runtime_version = result.get(
            "runtime_version",
            "legacy_v1"
        )

        run_name = (
            f"{scenario}_"
            f"{strategy}_"
            f"{runtime_version}_"
            f"r{repeat:02d}"
        )

        parameters = self.build_parameters(
            scenario,
            strategy,
            repeat,
            batch_id
        )

        # Runtime 최적화 파라미터
        parameters["runtime_version"] = (
            runtime_version
        )

        parameters["plan_cache_enabled"] = (
            runtime_version == "optimized_v2"
            and strategy == "ai"
        )

        parameters["transition_aware_cost"] = (
            runtime_version == "optimized_v2"
            and strategy == "ai"
        )

        parameters["exact_small_search_enabled"] = (
            runtime_version == "optimized_v2"
            and strategy == "ai"
        )

        metrics = self.build_metrics(result)

        tags = self.build_tags(result)

        with mlflow.start_run(
            experiment_id=self.experiment.experiment_id,
            run_name=run_name
        ) as run:

            # 실험 설정
            mlflow.log_params(parameters)

            # 정량적 성능 지표
            mlflow.log_metrics(metrics)

            # 실험 태그
            mlflow.set_tags(tags)

            # 전체 실행 보고서
            mlflow.log_dict(
                result,
                "reports/full_report.json"
            )

            # 주문별 결과
            mlflow.log_dict(
                {
                    "orders":
                        report["orders"]
                },
                "reports/order_results.json"
            )

            # 개별 작업 결과
            mlflow.log_dict(
                {
                    "tasks":
                        report["tasks"]
                },
                "reports/task_results.json"
            )

            # AI 스케줄링 판단 기록
            mlflow.log_dict(
                {
                    "planning_history":
                        report["planning_history"]
                },
                "decisions/planning_history.json"
            )

            # 실패 복구 및 작업 실행 기록
            mlflow.log_dict(
                {
                    "execution_history":
                        report["execution_history"]
                },
                "decisions/execution_history.json"
            )

            # 외부 이벤트 기록
            mlflow.log_dict(
                {
                    "external_event_history":
                        report["external_event_history"]
                },
                "events/external_events.json"
            )

            # 초기 및 최종 재고 기록
            mlflow.log_dict(
                {
                    "initial_inventory":
                        report["initial_inventory"],

                    "final_inventory":
                        report["inventory"]
                },
                "inventory/inventory_report.json"
            )

            # 최적화된 Runtime의 캐시 기록
            if runtime_version == "optimized_v2":

                mlflow.log_dict(
                    {
                        "plan_cache_hits":
                            metrics.get(
                                "plan_cache_hits", 0
                            ),

                        "fresh_planning_rounds":
                            metrics.get(
                                "fresh_planning_rounds", 0
                            ),

                        "plan_cache_invalidations":
                            metrics.get(
                                "plan_cache_invalidations", 0
                            ),

                        "plan_cache_hit_rate":
                            metrics.get(
                                "plan_cache_hit_rate"
                            ),

                        "cache_invalidation_history":
                            report.get(
                                "cache_invalidation_history",
                                []
                            )
                    },
                    "optimization/plan_cache_report.json"
                )

            run_id = run.info.run_id

        return {
            "run_id":
                run_id,

            "run_name":
                run_name,

            "experiment_id":
                self.experiment.experiment_id
        }
