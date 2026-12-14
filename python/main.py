
from pprint import pprint

from planner.jev_decision import JevDecisionMaker
from core.safety_manager import SafetyManager


def main():

    safety = SafetyManager()

    robot_state = {
        "robot": "Prebot",
        "current_task": "Place an ice cup on tray A",
        "event": "cup_tipped",
        "cup_state": "lying_down",
        "cup_reusable": False,
        "remaining_cups": 5,
        "workspace_safe": True,
        "retry_count": 0,
        "max_retries": 2
    }

    print("\n===== PREBOT ROBOT STATE =====")
    pprint(robot_state)

    # 1. 상태 사전 검증
    print("\n===== SAFETY CHECK =====")

    safety_result = safety.check_state(robot_state)
    pprint(safety_result)

    if not safety_result["allowed"]:
        print("\n===== FINAL ACTION =====")
        print(safety_result["action"])
        return

    # 2. JEV 의사결정
    print("\n===== JEV DECISION =====")

    try:
        jev = JevDecisionMaker()
        result = jev.decide_recovery(robot_state)

        pprint(result)

        decision = result["decisions"]["recovery_action"]
        selected_action = decision["action"]

    except Exception as error:
        print(f"JEV request failed: {type(error).__name__}")
        print("\n===== FINAL ACTION =====")
        print("request_human")
        return

    # 3. 선택된 행동 검증
    print("\n===== ACTION VALIDATION =====")

    validation_result = safety.validate_action(
        selected_action,
        robot_state
    )

    pprint(validation_result)

    # 4. 최종 행동 출력
    print("\n===== FINAL ACTION =====")
    print(validation_result["action"])


if __name__ == "__main__":
    main()
