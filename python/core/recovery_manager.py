
from planner.jev_decision import JevDecisionMaker


class RecoveryManager:

    RECOVERABLE_FAILURES = {
        "pick_failed",
        "object_dropped",
        "object_damaged"
    }

    def build_state(
        self,
        task,
        execution_result,
        robot_manager,
        inventory
    ):

        state = robot_manager.state

        order_uid = str(task.order_uid)

        reservation = inventory.reservations.get(
            order_uid,
            {}
        )

        return {
            "system": "Prebot",

            "decision_type": "failure_recovery",

            "simulation_mode":
                state.simulation_mode,

            "task_id": task.task_id,

            "order_id": task.order_id,

            "object_id": task.object_id,

            "target": task.target,

            "failure_type":
                execution_result.failure_type,

            "object_reusable":
                execution_result.object_reusable,

            "object_consumed":
                execution_result.object_consumed,

            "retry_count": task.retry_count,

            "max_retries": task.max_retries,

            "robot_status": state.status,

            "workspace_safe":
                state.workspace_safe,

            "emergency_stop":
                state.emergency_stop,

            "tray_available":
                robot_manager.is_tray_available(
                    task.target
                ),

            "remaining_stock":
                inventory.stock.get(
                    task.object_id,
                    0
                ),

            "reserved_for_order":
                reservation.get(
                    task.object_id,
                    0
                ),

            "available_replacement_stock":
                inventory.get_available().get(
                    task.object_id,
                    0
                )
        }

    def get_allowed_actions(self, state):

        # 1. 안전 및 로봇 상태 검증
        if (
            not state["simulation_mode"]
            or not state["workspace_safe"]
            or state["emergency_stop"]
            or state["robot_status"] != "paused"
        ):

            return ["request_human"]

        if not state["tray_available"]:

            return ["request_human"]

        if (
            state["failure_type"]
            not in self.RECOVERABLE_FAILURES
        ):

            return ["request_human"]

        # 2. 재시도 횟수 제한
        if (
            state["retry_count"]
            >= state["max_retries"]
        ):

            return ["request_human"]

        # 3. 재사용 가능한 기존 물품
        if (
            state["object_reusable"]
            and not state["object_consumed"]
        ):

            if (
                state["reserved_for_order"] > 0
                and state["remaining_stock"] > 0
            ):

                return [
                    "retry_pick",
                    "hold_order",
                    "request_human"
                ]

            return ["request_human"]

        # 4. 폐기된 물품의 대체 가능 여부
        if (
            state["object_consumed"]
            and not state["object_reusable"]
        ):

            if (
                state["available_replacement_stock"]
                > 0
            ):

                return [
                    "replace_object",
                    "hold_order",
                    "request_human"
                ]

            return ["hold_order"]

        # 물품 상태가 불확실하면 자동 복구 금지
        return ["request_human"]

    def build_questions(self, allowed_actions):

        all_criteria = {

            "retry_pick": (
                "Retry the same confirmed reusable "
                "object without consuming additional "
                "inventory."
            ),

            "replace_object": (
                "Reserve one replacement object "
                "of the exact same object type, "
                "then retry the failed task."
            ),

            "hold_order": (
                "Pause the affected order and retain "
                "remaining inventory reservations "
                "until recovery or replanning."
            ),

            "request_human": (
                "Stop automatic recovery and request "
                "human inspection or intervention."
            )
        }

        return {

            "recovery_action": {

                "type": "choice",

                "instructions": """
You are the failure recovery decision maker
for Prebot, a cafe consumables robot.

The provided state and allowed actions
have been checked by Python.

Choose exactly one allowed recovery action.

Decision rules:

1. Safety takes priority over efficiency.

2. If the failed object is confirmed reusable,
   has not been consumed, and retrying is allowed,
   prefer retry_pick for ordinary recoverable
   grasping failures.

3. If the failed object has been consumed or
   discarded and sufficient replacement stock
   is available, prefer replace_object when
   safe recovery is possible.

4. Never reuse an object confirmed damaged
   or discarded.

5. Never use another cup size or another
   object type as a replacement.

6. Use hold_order when the order cannot
   currently be completed.

7. Use request_human when the state is
   uncertain or human inspection is required.

8. Never exceed the retry limit.

9. Do not invent sensor readings, stock,
   safety conditions, or robot capabilities.

The robot is currently operating in a
simulation environment.

Return only a permitted recovery choice.
""",

                "criteria": {

                    action: all_criteria[action]

                    for action in allowed_actions
                }
            }
        }

    def decide(
        self,
        task,
        execution_result,
        robot_manager,
        inventory
    ):

        state = self.build_state(
            task,
            execution_result,
            robot_manager,
            inventory
        )

        allowed_actions = (
            self.get_allowed_actions(state)
        )

        decision = {

            "state": state,

            "allowed_actions":
                allowed_actions,

            "action": None,

            "decision_method": None,

            "jev_called": False,

            "jev_result": None,

            "error_type": None
        }

        # 명확한 규칙으로 판단 가능한 경우
        if len(allowed_actions) == 1:

            decision["action"] = (
                allowed_actions[0]
            )

            decision["decision_method"] = (
                "rule_based"
            )

            return decision

        # JEV 복구 판단
        try:

            jev = JevDecisionMaker()

            questions = self.build_questions(
                allowed_actions
            )

            decision["jev_called"] = True

            jev_result = jev.decide(
                state,
                questions
            )

            decision["jev_result"] = (
                jev_result
            )

            action = jev_result["decisions"][
                "recovery_action"
            ]["action"]

            # 허용된 복구 행동인지 다시 확인
            if action not in allowed_actions:

                raise ValueError(
                    "Invalid recovery action."
                )

            decision["action"] = action

            decision["decision_method"] = (
                "jev"
            )

        except Exception as error:

            # AI 판단 실패 시 안전하게 정지
            decision["action"] = (
                "request_human"
            )

            decision["decision_method"] = (
                "fallback"
            )

            decision["error_type"] = (
                type(error).__name__
            )

        return decision
