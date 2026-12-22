"""
[그룹 1: defender] Windows Defender 단독 실시간 감시 테스트
- 대상 TC: 28_0001 ~ 28_0004 (PSI_TC_antivirus_v2.xlsx)
"""

import pytest

from tests.security_checks.check_01_바이러스백신.antivirus_controller import (
    DEFENDER_NAME,
    find_av_state,
    inspect_windows_security_after_remediate,
)
from tests.security_checks.check_01_바이러스백신.conftest import (
    assert_detail_contains,
    click_check01_remediate_button,
    prepare_suite,
    run_inspection_and_get_check01,
    set_server_vaccines_and_sync,
    try_set_defender,
)


@pytest.mark.check01
@pytest.mark.check01_defender
@pytest.mark.tier_b
def test_010_디펜더_단독_실시간감시_안전검증(server_session, psi_client):
    """[28_0001] Defender 단독 ON -> 안전 및 'Windows Defender 실시간 감시 기능: 켜짐' 확인"""
    prepare_suite(need_v3=False, need_alyac=False, suite_label="그룹 1 (Defender 단독)")
    set_server_vaccines_and_sync(server_session, psi_client, [])

    if find_av_state(DEFENDER_NAME) != "ON":
        try_set_defender(True)

    res = run_inspection_and_get_check01(psi_client)
    assert res["status"] == "안전", f"[28_0001] 기대='안전', 실제={res['status']!r}"
    assert_detail_contains(res["detail_text"], "Windows Defender", "켜짐")


@pytest.mark.check01
@pytest.mark.check01_defender
@pytest.mark.tier_b
def test_020_디펜더_실시간감시_오프_조치_및_재점검(server_session, psi_client, state_guard):
    """
    Defender 단독 OFF 취약 탐지, 조치('Windows 보안') 및 ON 후 안전 전환 검증

    [28_0002] Defender 단독 OFF -> 취약 및 'Windows Defender 실시간 감시 기능: 꺼짐'
    [28_0003] 취약 상태에서 '조치' 클릭 -> 'Windows 보안 > 홈' 화면 출력 확인
    [28_0004] Windows 보안에서 Defender ON 후 재점검 -> 안전 전환 확인
    """
    prepare_suite(need_v3=False, need_alyac=False, suite_label="그룹 1 (Defender 단독)")
    set_server_vaccines_and_sync(server_session, psi_client, [])

    try_set_defender(False, state_guard=state_guard)
    res_vuln = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert res_vuln["status"] == "취약", f"[28_0002] 기대='취약', 실제={res_vuln['status']!r}"
    assert_detail_contains(res_vuln["detail_text"], "Windows Defender", "꺼짐")

    click_check01_remediate_button(psi_client["result_page"])
    sec_info = inspect_windows_security_after_remediate(
        enter_threat_page=False,
        action="defender_on",
        close_after=True,
    )
    assert sec_info["window_found"], "[28_0003] '조치' 클릭 후 Windows 보안 창이 열리지 않았습니다."
    assert sec_info["is_home_screen"], "[28_0003] 'Windows 보안 > 홈' 화면이 출력되지 않았습니다."

    res_safe = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert res_safe["status"] == "안전", f"[28_0004] 기대='안전', 실제={res_safe['status']!r}"
    assert_detail_contains(res_safe["detail_text"], "Windows Defender", "켜짐")
