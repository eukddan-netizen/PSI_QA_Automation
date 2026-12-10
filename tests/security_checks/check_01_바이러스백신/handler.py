"""
1. 바이러스 백신 설치 및 실행 여부 점검 전용 OS 핸들러
- common.check_harness / StateGuard 규격과 호환되는 set_vulnerable / set_secure / is_secure 제공
- 실제 백신 제어는 antivirus_controller.py에 위임
"""

from typing import Tuple

from common.os_utils import StateGuard
from tests.security_checks.check_01_바이러스백신.antivirus_controller import (
    DEFENDER_NAME,
    get_antivirus_state_map,
    is_alyac_installed,
    is_v3_installed,
    set_alyac_realtime,
    set_defender_realtime,
    set_v3_realtime,
)


def set_vulnerable(guard: StateGuard) -> None:
    """
    원래 백신 실시간 감시 상태를 StateGuard에 백업한 뒤,
    현재 PC에 설치된 모든 백신의 실시간 감시를 OFF하여 취약 상태를 주입합니다.
    """
    before_map = get_antivirus_state_map()

    def _restore() -> None:
        if before_map.get(DEFENDER_NAME) == "ON":
            set_defender_realtime(True)
        if is_v3_installed() and any("V3" in k and v == "ON" for k, v in before_map.items()):
            set_v3_realtime(True)
        if is_alyac_installed() and any(
            ("알약" in k or "ALYac" in k) and v == "ON" for k, v in before_map.items()
        ):
            set_alyac_realtime(True)

    guard.add_restore(f"백신 실시간 감시 원복 ({before_map})", _restore)

    if is_v3_installed():
        set_v3_realtime(False)
    if is_alyac_installed():
        set_alyac_realtime(False)
    if get_antivirus_state_map().get(DEFENDER_NAME) == "ON":
        set_defender_realtime(False)


def set_secure(guard: StateGuard) -> None:
    """
    원래 상태를 백업한 뒤 현재 PC의 주력 백신(V3 -> 알약 -> Defender 순)을 활성화합니다.
    """
    before_map = get_antivirus_state_map()

    def _restore() -> None:
        for name, state in before_map.items():
            want_on = state == "ON"
            if name == DEFENDER_NAME:
                try:
                    set_defender_realtime(want_on)
                except Exception:
                    pass

    guard.add_restore(f"백신 실시간 감시 원복 ({before_map})", _restore)

    if is_v3_installed():
        set_v3_realtime(True)
    elif is_alyac_installed():
        set_alyac_realtime(True)
    else:
        set_defender_realtime(True)


def is_secure() -> Tuple[bool, str]:
    """
    SecurityCenter2(AntivirusProduct) 기준으로 현재 OS에 실시간 감시가 켜진
    백신이 1개 이상 존재하는지 (안전여부 bool, 상세설명 str) 반환합니다.
    """
    smap = get_antivirus_state_map()
    active = [name for name, state in smap.items() if state == "ON"]
    if active:
        return True, f"활성 백신 존재: {active} (전체: {smap})"
    return False, f"활성 백신 없음 (전체: {smap})"
