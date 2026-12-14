
class SafetyManager:

    def check_state(self, state):

        required_fields = {
            "workspace_safe": bool,
            "retry_count": int,
            "max_retries": int,
            "remaining_cups": int,
            "cup_reusable": bool
        }

        # 필수 상태 정보 검증
        for field, expected_type in required_fields.items():
            if type(state.get(field)) is not expected_type:
                return {
                    "allowed": False,
                    "action": "request_human",
                    "reason": f"Invalid or missing field: {field}"
                }

        # 비정상 수치 검증
        if (
            state["retry_count"] < 0
            or state["max_retries"] <= 0
            or state["remaining_cups"] < 0
        ):
            return {
                "allowed": False,
                "action": "request_human",
                "reason": "Invalid robot state values."
            }

        # 작업 공간 안전 확인
        if not state["workspace_safe"]:
            return {
                "allowed": False,
                "action": "request_human",
                "reason": "Workspace is not safe."
            }

        # 최대 재시도 횟수 확인
        if state["retry_count"] >= state["max_retries"]:
            return {
                "allowed": False,
                "action": "request_human",
                "reason": "Maximum retry count reached."
            }

        return {
            "allowed": True,
            "action": None,
            "reason": "Initial state validation passed."
        }

    def validate_action(self, action, state):

        state_check = self.check_state(state)

        if not state_check["allowed"]:
            return state_check

        if action == "replace_cup":
            if state["remaining_cups"] <= 0:
                return {
                    "allowed": False,
                    "action": "hold_order",
                    "reason": "No replacement cups available."
                }

            if state["cup_reusable"]:
                return {
                    "allowed": False,
                    "action": "request_human",
                    "reason": "Replacement is not justified."
                }

        elif action == "retry_pick":
            if not state["cup_reusable"]:
                return {
                    "allowed": False,
                    "action": "request_human",
                    "reason": "Current cup cannot be reused."
                }

        elif action not in ["hold_order", "request_human"]:
            return {
                "allowed": False,
                "action": "request_human",
                "reason": "Unknown action."
            }

        return {
            "allowed": True,
            "action": action,
            "reason": "Action validation passed."
        }
