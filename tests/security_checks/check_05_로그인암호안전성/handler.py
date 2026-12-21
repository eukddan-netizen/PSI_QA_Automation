"""
5. 로그인 암호 안전성 점검 전용 OS 핸들러
- StateGuard 종료 시 원래 기본 테스트 암호(47tfhn)로 반드시 원복되도록 백업 콜백을 등록합니다.
"""

from typing import Tuple

from common.os_utils import StateGuard
from tests.security_checks.check_05_로그인암호안전성.password_controller import (
    DEFAULT_TEST_PASSWORD,
    SAFE_SAMPLE_PASSWORDS,
    ensure_default_password,
    get_current_username,
    set_windows_password,
)


def set_vulnerable(guard: StateGuard) -> None:
    """기본 테스트 암호(47tfhn, 6자·2종 취약)로 설정하고 종료 시 47tfhn 원복을 예약합니다."""
    guard.register_callback(ensure_default_password, label="Windows 테스트 계정 기본 암호(47tfhn) 원복")
    set_windows_password(DEFAULT_TEST_PASSWORD)


def set_secure(guard: StateGuard) -> None:
    """안전 기준(9자 이상·3종 조합·사용자명 미포함) 암호로 설정하고 종료 시 47tfhn 원복을 예약합니다."""
    guard.register_callback(ensure_default_password, label="Windows 테스트 계정 기본 암호(47tfhn) 원복")
    set_windows_password(SAFE_SAMPLE_PASSWORDS["lower_upper_special"])


def is_secure() -> Tuple[bool, str]:
    """Windows 로컬 계정의 암호 평문은 OS에서 역조회할 수 없으므로 현재 계정 정보를 반환합니다."""
    return True, f"계정({get_current_username()}) 암호 상태는 PSI 점검 결과로 검증"
