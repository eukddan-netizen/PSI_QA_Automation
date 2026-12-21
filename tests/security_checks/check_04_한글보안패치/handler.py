"""
4. 한글 프로그램 최신 보안 패치 점검 전용 OS 핸들러
- StateGuard를 연동해 한글 2024 구버전 설치(취약) / 미설치 원복(안전) / OS 상태 검증을 제공합니다.
"""

from typing import Tuple

from common.os_utils import StateGuard
from tests.security_checks.check_04_한글보안패치.hwp_controller import (
    ensure_hwp2024_outdated_installed,
    ensure_hwp_not_installed,
    get_hwp2024_version,
    is_hwp_installed,
)


def set_vulnerable(guard: StateGuard) -> None:
    """한글 2024 구버전(업데이트 필요)을 설치하고 종료 시 제거 원복을 등록합니다."""
    was_installed = is_hwp_installed()
    if not was_installed:
        guard.add_restore("한글 2024 제거(원래 미설치 상태 복원)", ensure_hwp_not_installed)
    ensure_hwp2024_outdated_installed(force_reinstall=False)


def set_secure(guard: StateGuard) -> None:
    """한글을 제거하여 미설치(안전) 상태를 구성합니다."""
    ensure_hwp_not_installed()


def is_secure() -> Tuple[bool, str]:
    """
    현재 OS의 한글 설치 여부 및 버전 정보를 반환합니다.
    (미설치 시 안전 True, 설치 시 버전 문자열과 함께 상태 설명 반환)
    """
    if not is_hwp_installed():
        return True, "한컴오피스 한글 미설치 상태"
    ver = get_hwp2024_version()
    return False, f"한컴오피스 한글 2024 설치됨 (버전: {ver or '확인불가'})"
