"""
6. 로그인 암호 분기별 변경 여부 점검 전용 OS 핸들러
- password_age_controller를 이용해 과거 PasswordLastSet 주입(취약) / 현재 시각 초기화(안전) 및
  Win32 NetUserGetInfo 기반 실제 경과일 검증을 제공합니다.
"""

from __future__ import annotations

from typing import Tuple

from common.os_utils import StateGuard
from tests.security_checks.check_06_로그인암호분기변경.password_age_controller import (
    DEFAULT_TEST_PASSWORD,
    get_password_age_days,
    reset_password_and_age_to_default,
    set_password_age,
)


def set_vulnerable(guard: StateGuard, days: int = 120) -> None:
    """테스트 종료 시 기본 암호/현재 시각 복구 가드를 등록한 뒤 N일 경과 취약 상태를 주입합니다."""
    guard.register_restore(reset_password_and_age_to_default)
    set_password_age(days=days, password=DEFAULT_TEST_PASSWORD)


def set_secure(guard: StateGuard) -> None:
    """테스트 종료 시 기본 암호/현재 시각 복구 가드를 등록한 뒤 0일 경과 안전 상태를 주입합니다."""
    guard.register_restore(reset_password_and_age_to_default)
    set_password_age(days=0, password=DEFAULT_TEST_PASSWORD)


def is_secure(limit_days: int = 90) -> Tuple[bool, str]:
    """현재 실제 OS 암호 경과일이 limit_days(기본 90일) 이내인지 반환합니다."""
    age_days = get_password_age_days()
    ok = age_days <= float(limit_days)
    return ok, f"PasswordLastSet 경과={age_days:.4f}일 (기준={limit_days}일 이내)"
