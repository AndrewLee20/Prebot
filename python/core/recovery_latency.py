
import math
import time


class TimedRecoveryDecision:

    def __init__(self, inner, manager, runtime):

        self.inner = inner
        self.manager = manager
        self.runtime = runtime

    # 기존 Recovery Manager의 다른 기능 유지
    def __getattr__(self, name):

        return getattr(
            self.inner,
            name
        )

    def decide(self, *args, **kwargs):

        task = kwargs.get("task")

        if task is None and args:

            task = args[0]

        started_at_sec = (
            self.runtime.elapsed_sec
            + self.manager.elapsed_sec
        )

        decision = None
        error_type = None

        start_time = (
            self.runtime.get_recovery_clock()
        )

        try:

            decision = self.inner.decide(
                *args,
                **kwargs
            )

            return decision

        except Exception as error:

            error_type = type(error).__name__

            raise

        finally:

            duration_sec = (
                self.runtime.get_recovery_clock()
                - start_time
            )

            if (
                not math.isfinite(duration_sec)
                or duration_sec < 0
            ):

                raise ValueError(
                    "Invalid recovery decision duration."
                )

            # 주문 내부 가상 시간 증가
            self.manager.elapsed_sec += (
                duration_sec
            )

            # 로봇 작업 시간과 분리하기 위한 기록
            self.manager.recovery_decision_time_sec += (
                duration_sec
            )

            # Runtime 전체 복구 판단 시간
            self.runtime.recovery_decision_time_sec += (
                duration_sec
            )

            decision_data = (
                decision
                if isinstance(decision, dict)
                else {}
            )

            record = {
                "task_id":
                    getattr(task, "task_id", None),

                "order_id":
                    getattr(task, "order_id", None),

                "started_at_sec":
                    started_at_sec,

                "finished_at_sec":
                    started_at_sec + duration_sec,

                "duration_sec":
                    duration_sec,

                "action":
                    decision_data.get("action"),

                "decision_method":
                    decision_data.get(
                        "decision_method"
                    ),

                "jev_called":
                    decision_data.get(
                        "jev_called", False
                    ),

                "decision_returned":
                    decision is not None,

                "error_type": (
                    error_type
                    or decision_data.get("error_type")
                )
            }

            self.runtime.recovery_latency_history.append(
                record
            )


class RecoveryLatencyMixin:

    TIME_MODEL = "latency_aware_full_v2"

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        self.recovery_decision_time_sec = 0.0

        self.recovery_latency_history = []

    # ==========================================
    # 1. 복구 판단 시간 측정
    # ==========================================

    def get_recovery_clock(self):

        return time.perf_counter()

    # ==========================================
    # 2. 기존 Recovery Manager 연결
    # ==========================================

    def configure_order_manager(self, manager):

        super().configure_order_manager(
            manager
        )

        manager.recovery_decision_time_sec = 0.0

        manager.recovery_manager = (
            TimedRecoveryDecision(
                inner=manager.recovery_manager,

                manager=manager,

                runtime=self
            )
        )

    # ==========================================
    # 3. 전체 시간 모델 검증
    # ==========================================

    def get_report(self):

        report = super().get_report()

        summary = report["summary"]

        accounted_time = (
            self.busy_sec
            + self.idle_sec
            + self.planning_time_sec
            + self.recovery_decision_time_sec
        )

        accounting_error = abs(
            self.elapsed_sec
            - accounted_time
        )

        report["time_model"] = (
            self.TIME_MODEL
        )

        report["recovery_latency_history"] = (
            self.recovery_latency_history
        )

        summary.update({

            "recovery_decision_time_sec":
                round(
                    self.recovery_decision_time_sec,
                    6
                ),

            "recovery_decision_count":
                len(
                    self.recovery_latency_history
                ),

            "total_decision_time_sec":
                round(
                    self.planning_time_sec
                    + self.recovery_decision_time_sec,
                    6
                ),

            "time_accounting_error_sec":
                round(accounting_error, 6),

            "time_accounting_consistent":
                accounting_error <= 0.05,

            "planning_latency_included":
                True,

            "recovery_latency_included":
                True
        })

        return report
