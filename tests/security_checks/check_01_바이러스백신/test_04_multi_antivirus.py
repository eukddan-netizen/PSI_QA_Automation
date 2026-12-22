"""
[그룹 4: multi] 복수 백신(V3 Lite + 알약) 조합 및 복수 지정 정책 테스트
- 대상 TC: 28_0016 ~ 28_0021, 28_0026 (PSI_TC_antivirus_v2.xlsx)
"""

import pytest

from tests.security_checks.check_01_바이러스백신.antivirus_controller import (
    ALYAC_NAME,
    V3_NAME,
    inspect_windows_security_after_remediate,
    set_alyac_realtime,
    set_v3_realtime,
)
from tests.security_checks.check_01_바이러스백신.conftest import (
    assert_detail_contains,
    click_check01_remediate_button,
    prepare_suite,
    run_inspection_and_get_check01,
    set_server_vaccines_and_sync,
)


@pytest.mark.check01
@pytest.mark.check01_multi
@pytest.mark.tier_b
def test_010_복수백신_V3_알약_상태조합_및_조치검증(server_session, psi_client):
    """
    복수 백신(V3+알약) 4가지 ON/OFF 조합 판정 및 취약 상태 조치·안전 전환 검증

    [28_0016] (V3 ON,  알약 ON)  -> 안전
    [28_0017] (V3 ON,  알약 OFF) -> 안전 (대칭 조합 보완)
    [28_0018] (V3 OFF, 알약 ON)  -> 안전
    [28_0019] (V3 OFF, 알약 OFF) -> 취약
    [28_0020] 취약 상태 조치 클릭 -> Windows 보안 > 홈 출력 (바이러스 및 위협 방지에 V3만 노출)
    [28_0021] Windows 보안 내 V3 켜기/열기로 V3 ON 후 재점검 -> 안전
    """
    prepare_suite(need_v3=True, need_alyac=True, suite_label="그룹 4 (복수 백신)")
    set_server_vaccines_and_sync(server_session, psi_client, [])

    # 28_0016: (O, O) -> 안전
    set_v3_realtime(True)
    set_alyac_realtime(True)
    r16 = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert r16["status"] == "안전"
    assert_detail_contains(r16["detail_text"], V3_NAME, ALYAC_NAME, "켜짐")

    # 28_0017: (O, X) -> 안전
    set_alyac_realtime(False)
    r17 = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert r17["status"] == "안전"

    # 28_0018: (X, O) -> 안전
    set_v3_realtime(False)
    set_alyac_realtime(True)
    r18 = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert r18["status"] == "안전"

    # 28_0019: (X, X) -> 취약
    set_alyac_realtime(False)
    r19 = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert r19["status"] == "취약"

    # 28_0020 & 28_0021: 조치 클릭 -> V3만 노출 확인 -> V3 ON -> 재점검 안전
    click_check01_remediate_button(psi_client["result_page"])
    sec_info = inspect_windows_security_after_remediate(
        enter_threat_page=True,
        action="v3_on",
        close_after=True,
    )
    assert sec_info["window_found"] and sec_info["is_home_screen"]
    assert sec_info["has_v3_entry"], "[28_0020] Windows 보안에 V3 항목이 표시되지 않았습니다."
    assert not sec_info["has_defender_manage_settings"], (
        "[28_0020] V3 공존 환경에서 Defender 설정 관리 항목이 노출되었습니다."
    )

    r21 = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert r21["status"] == "안전"
    assert_detail_contains(r21["detail_text"], V3_NAME, "켜짐")


@pytest.mark.check01
@pytest.mark.check01_multi
@pytest.mark.tier_b
def test_020_서버_복수백신_지정_OR조건_검증(server_session, psi_client):
    """[28_0026] 서버 'AhnLab V3 Lite', '알약' 복수 등록 + (V3 OFF, 알약 ON) -> 안전 (OR 조건)"""
    prepare_suite(need_v3=True, need_alyac=True, suite_label="그룹 4 (서버 복수 지정 OR)")
    set_server_vaccines_and_sync(server_session, psi_client, [V3_NAME, ALYAC_NAME])

    try:
        set_v3_realtime(False)
        set_alyac_realtime(True)
        res = run_inspection_and_get_check01(psi_client, use_reinspect=False)
        assert res["status"] == "안전", f"[28_0026] 기대='안전'(OR 조건), 실제={res['status']!r}"
    finally:
        set_v3_realtime(True)
        set_server_vaccines_and_sync(server_session, psi_client, [])
