"""
[그룹 5: v3] AhnLab V3 Lite 단독 및 서버 'AhnLab V3 Lite' 단일 지정 테스트
- 대상 TC: 28_0005 ~ 28_0008, 28_0022, 28_0023 (PSI_TC_antivirus_v2.xlsx)
"""

import pytest

from tests.security_checks.check_01_바이러스백신.antivirus_controller import (
    ALYAC_NAME,
    DEFENDER_NAME,
    V3_NAME,
    inspect_windows_security_after_remediate,
    set_v3_realtime,
)
from tests.security_checks.check_01_바이러스백신.conftest import (
    assert_detail_contains,
    click_check01_remediate_button,
    prepare_suite,
    run_inspection_and_get_check01,
    schedule_final_av_cleanup,
    set_server_vaccines_and_sync,
)


@pytest.mark.check01
@pytest.mark.check01_v3
@pytest.mark.tier_b
def test_010_V3_단독_설치_실시간감시_조치_재점검(server_session, psi_client):
    """
    V3 단독 ON/OFF 실시간 감시 판정, 조치('Windows 보안') 및 안전 전환 검증

    [28_0005] V3 단독 ON (Defender OFF) -> 안전
    [28_0006] V3 단독 OFF -> 취약
    [28_0007] 조치 클릭 -> Windows 보안 > 홈 출력 (Defender 대신 V3 켜기/열기만 표시)
    [28_0008] V3 ON 후 재점검 -> 안전
    """
    prepare_suite(need_v3=True, need_alyac=False, suite_label="그룹 5 (V3 단독)")
    set_server_vaccines_and_sync(server_session, psi_client, [])

    set_v3_realtime(True)
    r05 = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert r05["status"] == "안전"
    assert_detail_contains(r05["detail_text"], V3_NAME, "켜짐", DEFENDER_NAME, "꺼짐")

    set_v3_realtime(False)
    r06 = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert r06["status"] == "취약"
    assert_detail_contains(r06["detail_text"], V3_NAME, "꺼짐", DEFENDER_NAME, "꺼짐")

    click_check01_remediate_button(psi_client["result_page"])
    sec_info = inspect_windows_security_after_remediate(
        enter_threat_page=True,
        action="v3_on",
        close_after=True,
    )
    assert sec_info["window_found"] and sec_info["is_home_screen"]
    assert sec_info["has_v3_entry"]
    assert not sec_info["has_defender_manage_settings"]

    r08 = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert r08["status"] == "안전"
    assert_detail_contains(r08["detail_text"], V3_NAME, "켜짐", DEFENDER_NAME, "꺼짐")


@pytest.mark.check01
@pytest.mark.check01_v3
@pytest.mark.tier_b
def test_020_서버_V3_단일지정_온오프_검증(server_session, psi_client):
    """
    서버 'AhnLab V3 Lite' 단일 지정 상태에서 V3 ON(안전) / OFF(취약) 판정 검증

    [28_0022] 서버 'AhnLab V3 Lite' 단일 지정 + V3 ON  -> 안전
    [28_0023] 서버 'AhnLab V3 Lite' 단일 지정 + V3 OFF -> 취약
    """
    prepare_suite(need_v3=True, need_alyac=False, suite_label="그룹 5 (서버 V3 단일 지정)")
    set_server_vaccines_and_sync(server_session, psi_client, [V3_NAME])

    try:
        set_v3_realtime(True)
        r22 = run_inspection_and_get_check01(psi_client, use_reinspect=False)
        assert r22["status"] == "안전"
        assert_detail_contains(r22["detail_text"], V3_NAME, "켜짐")

        set_v3_realtime(False)
        r23 = run_inspection_and_get_check01(psi_client, use_reinspect=True)
        assert r23["status"] == "취약"
        assert_detail_contains(r23["detail_text"], V3_NAME, "꺼짐")
    finally:
        set_v3_realtime(True)
        set_server_vaccines_and_sync(server_session, psi_client, [])


@pytest.mark.check01
@pytest.mark.check01_v3
@pytest.mark.tier_b
def test_030_서버_알약_단일지정_V3_차단검증(server_session, psi_client):
    """[28_0030] 서버 '알약' 단일 지정, PC V3 ON(알약 미설치) -> 취약 및 지정 백신 안내 문구 확인"""
    prepare_suite(need_v3=True, need_alyac=False, suite_label="그룹 5 (서버 알약 필터링)")
    set_v3_realtime(True)
    set_server_vaccines_and_sync(server_session, psi_client, [ALYAC_NAME])

    try:
        res = run_inspection_and_get_check01(psi_client, use_reinspect=False)
        assert res["status"] == "취약", f"[V3 차단] 기대='취약', 실제={res['status']!r}"
        assert_detail_contains(res["detail_text"], "관리자가 지정한", ALYAC_NAME)
    finally:
        set_server_vaccines_and_sync(server_session, psi_client, [])
        schedule_final_av_cleanup()
