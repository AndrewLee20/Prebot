
import math
import time


class LatencyAwareRuntimeMixin:

    MAX_PLANNING_ROUNDS = 100

    # 계획을 다시 수립해야 하는 외부 이벤트
    REPLANNING_EVENTS = {
        "order_received",
        "inventory_restocked"
    }

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        self.planning_time_sec = 0.0
        self.discarded_plans = 0
        self.latency_history = []
        self.latency_aware = True

    # ==========================================
    # 1. 시간 측정
    # ==========================================

    def get_clock(self):

        return time.perf_counter()

    # ==========================================
    # 2. 작업 목록 비교
    # ==========================================

    @staticmethod
    def ready_task_signature(tasks):

        return {
            task.task_id:
                task.model_dump(mode="json")

            for task in tasks
        }

    # ==========================================
    # 3. 기존 캐시 무효화
    # ==========================================

    def invalidate_latency_cache(self, reason):

        invalidate = getattr(
            self,
            "invalidate_cached_plan",
            None
        )

        if callable(invalidate):

            invalidate(reason)

    # ==========================================
    # 4. 지연 시간 반영
    # ==========================================

    def advance_planning_time(self, duration_sec):

        if (
            not math.isfinite(duration_sec)
            or duration_sec < 0
        ):

            raise ValueError(
                "Invalid planning duration."
            )

        self.planning_time_sec += duration_sec

        self.elapsed_sec += duration_sec

    # ==========================================
    # 5. 계획 수립 도중 발생한 환경 변화 검사
    # ==========================================

    def get_replanning_reasons(
        self,
        before_signature,
        after_signature,
        processed_events,
        before_held_orders,
        after_held_orders
    ):

        reasons = []

        # 실행 가능 작업 및 트레이 배정 변경
        if before_signature != after_signature:

            reasons.append(
                "ready_tasks_changed"
            )

        # 신규 주문 및 재고 보충 직접 감지
        for event in processed_events:

            if event.get("status") != "applied":

                continue

            event_type = event.get("event_type")

            if event_type in self.REPLANNING_EVENTS:

                reasons.append(event_type)

        # 보류 주문 상태 변화 감지
        if before_held_orders != after_held_orders:

            reasons.append(
                "held_orders_changed"
            )

        # 중복 사유 제거
        return list(
            dict.fromkeys(reasons)
        )

    # ==========================================
    # 6. 지연 시간을 고려한 주문 선택
    # ==========================================

    def choose_next_order(self, ready_tasks):

        current_tasks = ready_tasks

        for planning_round in range(
            self.MAX_PLANNING_ROUNDS
        ):

            if not current_tasks:

                return None

            can_schedule, reason = (
                self.robot_manager.can_schedule()
            )

            if not can_schedule:

                self.invalidate_latency_cache(reason)

                return None

            # ----------------------------------
            # 계획 수립 이전 환경 기록
            # ----------------------------------

            before_signature = (
                self.ready_task_signature(
                    current_tasks
                )
            )

            before_held_orders = set(
                self.held_orders
            )

            started_at_sec = self.elapsed_sec

            history_size = len(
                self.planning_history
            )

            # ----------------------------------
            # 전체 계획 수립 시간 측정
            # ----------------------------------

            start_time = self.get_clock()

            try:

                selected = super().choose_next_order(
                    current_tasks
                )

            finally:

                duration_sec = (
                    self.get_clock()
                    - start_time
                )

                self.advance_planning_time(
                    duration_sec
                )

            # ----------------------------------
            # 계획 수립 기록에 시간 정보 추가
            # ----------------------------------

            new_records = self.planning_history[
                history_size:
            ]

            for record in new_records:

                record["planning_started_at_sec"] = (
                    started_at_sec
                )

                record["planning_finished_at_sec"] = (
                    self.elapsed_sec
                )

                record["planning_duration_sec"] = (
                    duration_sec
                )

                record["plan_discarded"] = False

                record["replanning_reasons"] = []

            latency_record = {
                "planning_round":
                    len(self.latency_history) + 1,

                "started_at_sec":
                    started_at_sec,

                "finished_at_sec":
                    self.elapsed_sec,

                "duration_sec":
                    duration_sec,

                "discarded":
                    False,

                "replanning_reasons":
                    []
            }

            self.latency_history.append(
                latency_record
            )

            if selected is None:

                return None

            # ----------------------------------
            # 계획 수립 도중 발생한 이벤트 검사
            # ----------------------------------

            next_event_time = (
                self.event_manager.next_event_time()
            )

            events_due = (
                next_event_time is not None

                and next_event_time <= self.elapsed_sec
            )

            if not events_due:

                return selected

            self.log(
                "events_during_planning",
                {
                    "planning_started_at_sec":
                        started_at_sec,

                    "planning_finished_at_sec":
                        self.elapsed_sec
                }
            )

            # 이벤트 처리 전 기록 개수 저장
            event_history_size = len(
                self.event_manager.history
            )

            # ----------------------------------
            # 외부 이벤트 처리
            # ----------------------------------

            events_ok = self.process_events()

            if not events_ok:

                self.invalidate_latency_cache(
                    "event_processing_failed"
                )

                return None

            processed_events = (
                self.event_manager.history[
                    event_history_size:
                ]
            )

            # 재고 보충 시 보류 주문 재활성화
            self.reactivate_held_orders()

            updated_tasks = (
                self.get_ready_candidates()
            )

            after_signature = (
                self.ready_task_signature(
                    updated_tasks
                )
            )

            after_held_orders = set(
                self.held_orders
            )

            # ----------------------------------
            # 안전 상태 재검증
            # ----------------------------------

            can_schedule, reason = (
                self.robot_manager.can_schedule()
            )

            if not can_schedule:

                self.invalidate_latency_cache(reason)

                return None

            # ----------------------------------
            # 재계획 필요 여부 판단
            # ----------------------------------

            replanning_reasons = (
                self.get_replanning_reasons(

                    before_signature=(
                        before_signature
                    ),

                    after_signature=(
                        after_signature
                    ),

                    processed_events=(
                        processed_events
                    ),

                    before_held_orders=(
                        before_held_orders
                    ),

                    after_held_orders=(
                        after_held_orders
                    )
                )
            )

            # 환경 변화가 없으면 기존 계획 유지
            if not replanning_reasons:

                return selected

            # ----------------------------------
            # 기존 계획 폐기 및 재계획
            # ----------------------------------

            self.discarded_plans += 1

            latency_record["discarded"] = True

            latency_record["discard_reason"] = (
                "environment_changed_during_planning"
            )

            latency_record["replanning_reasons"] = (
                replanning_reasons
            )

            for record in new_records:

                record["plan_discarded"] = True

                record["discard_reason"] = (
                    "environment_changed_during_planning"
                )

                record["replanning_reasons"] = (
                    replanning_reasons
                )

            self.invalidate_latency_cache(
                "environment_changed_during_planning"
            )

            self.log(
                "latency_aware_replanning",
                {
                    "discarded_plans":
                        self.discarded_plans,

                    "reason":
                        "environment_changed_during_planning",

                    "replanning_reasons":
                        replanning_reasons
                }
            )

            # 새로운 환경에서 계획 재수립
            current_tasks = updated_tasks

        raise RuntimeError(
            "Maximum planning rounds exceeded."
        )

    # ==========================================
    # 7. 평가 보고서
    # ==========================================

    def get_report(self):

        report = super().get_report()

        summary = report["summary"]

        busy = summary["robot_busy_sec"]

        idle = summary["robot_idle_sec"]

        total = summary["total_elapsed_sec"]

        accounted_time = (
            busy
            + idle
            + self.planning_time_sec
        )

        accounting_error = abs(
            total - accounted_time
        )

        report["time_model"] = (
            "latency_aware_planning_v1"
        )

        report["latency_history"] = (
            self.latency_history
        )

        summary.update({
            "planning_time_sec":
                round(
                    self.planning_time_sec,
                    6
                ),

            "discarded_plans":
                self.discarded_plans,

            "planning_decisions":
                len(self.latency_history),

            "time_accounting_error_sec":
                round(accounting_error, 6),

            "time_accounting_consistent":
                accounting_error <= 0.05,

            "planning_latency_included":
                True,

            "recovery_latency_included":
                False
        })

        return report
