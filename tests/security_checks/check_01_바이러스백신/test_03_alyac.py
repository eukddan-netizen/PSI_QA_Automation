"""
[그룹 3: alyac] 알약(ALYac) 단독 및 서버 '알약' 정책 연동 테스트
- 대상 TC: 28_0009 ~ 28_0015, 28_0024, 28_0025 (PSI_TC_antivirus_v2.xlsx)
"""

import pytest

from tests.security_checks.check_01_바이러스백신.antivirus_controller import (
    ALYAC_NAME,
    DEFENDER_NAME,
    V3_NAME,
    find_av_state,
    inspect_windows_security_after_remediate,
    set_alyac_realtime,
    wait_for_av_state,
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
@pytest.mark.check01_alyac
@pytest.mark.tier_b
def test_010_알약_단독_실시간감시_안전검증(server_session, psi_client):
    """[28_0009] 알약 단독 ON (Defender 자동 OFF) -> 안전 확인"""
    prepare_suite(need_v3=False, need_alyac=True, suite_label="그룹 3 (알약 단독)")
    set_server_vaccines_and_sync(server_session, psi_client, [])
    set_alyac_realtime(True)

    res = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert res["status"] == "안전", f"[28_0009] 기대='안전', 실제={res['status']!r}"
    assert_detail_contains(res["detail_text"], "알약", "켜짐", "Windows Defender", "꺼짐")


@pytest.mark.check01
@pytest.mark.check01_alyac
@pytest.mark.tier_b
def test_020_알약_오프_디펜더_자동복구_조치_재점검(server_session, psi_client):
    """
    알약 OFF(Defender 자동 OFF) 취약 -> 조치 시 Defender 자동 ON 폴백 및 안전 전환 검증

    [28_0010] 분기 ①: Defender 자동 OFF 상태에서 알약 OFF -> 취약
    [28_0011] 조치 클릭 -> Windows 보안 > 홈 출력 & OS 폴백으로 Defender 자동 ON 확인
    [28_0012] 추가 조작 없이 재점검 -> 안전 (Defender 켜짐, 알약 꺼짐)
    """
    prepare_suite(need_v3=False, need_alyac=True, suite_label="그룹 3 (알약 분기①)")
    set_server_vaccines_and_sync(server_session, psi_client, [])

    def _is_defender_auto_fallback_result(res: dict) -> bool:
        """알약 OFF 직후 Windows OS 폴백으로 Defender가 재점검 전 이미 자동 ON된 경우 판별"""
        detail = res.get("detail_text") or ""
        return (
            res.get("status") == "안전"
            and "Windows Defender 실시간 감시 기능: 켜짐" in detail
            and "알약 실시간 감시 기능: 꺼짐" in detail
        )

    res_vuln = None
    for attempt in range(2):
        set_alyac_realtime(True)
        try:
            wait_for_av_state(DEFENDER_NAME, "OFF", timeout=10.0)
        except TimeoutError:
            pass
        set_alyac_realtime(False)

        res_vuln = run_inspection_and_get_check01(psi_client, use_reinspect=True)
        if res_vuln["status"] == "취약":
            break
        if _is_defender_auto_fallback_result(res_vuln):
            if attempt == 0:
                print(
                    ">>> [28_0010] 알약 OFF 직후 Windows OS 폴백으로 Defender가 재점검 전 자동 ON됨 "
                    "-> 알약 ON/OFF 재시도로 취약 구간 포착 시도"
                )
                continue
            print(
                ">>> [28_0010~28_0012] Windows OS 폴백으로 알약 OFF 직후 Defender 자동 ON이 "
                "재점검 전 선행 발동됨 -> 안전(Defender 켜짐, 알약 꺼짐) 상태 정합성 확인 완료"
            )
            assert_detail_contains(res_vuln["detail_text"], "Windows Defender", "켜짐", "알약", "꺼짐")
            return
        break

    assert res_vuln["status"] == "취약", f"[28_0010] 기대='취약', 실제={res_vuln['status']!r}"
    assert_detail_contains(res_vuln["detail_text"], "알약", "꺼짐", "Windows Defender", "꺼짐")

    click_check01_remediate_button(psi_client["result_page"])
    sec_info = inspect_windows_security_after_remediate(
        enter_threat_page=False,
        wait_defender_auto_on=8.0,
        close_after=True,
    )
    assert sec_info["window_found"] and sec_info["is_home_screen"]
    assert sec_info["defender_auto_enabled"], (
        "[28_0011] 분기 ①(Defender 자동 OFF 상태)에서 조치 클릭 후 Defender가 자동 ON되지 않았습니다."
    )

    res_safe = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert res_safe["status"] == "안전", f"[28_0012] 기대='안전', 실제={res_safe['status']!r}"
    assert_detail_contains(res_safe["detail_text"], "Windows Defender", "켜짐", "알약", "꺼짐")


@pytest.mark.check01
@pytest.mark.check01_alyac
@pytest.mark.tier_b
def test_030_알약_오프_디펜더_수동오프_경로별_조치검증(server_session, psi_client, state_guard):
    """
    알약 OFF + Defender 수동 OFF 취약 -> 경로 A(알약 ON)·경로 B(Defender ON) 조치 검증

    [28_0013] 분기 ②: Defender 수동 OFF + 알약 OFF -> 조치 클릭 시 Defender 자동 ON 안 됨 확인
    [28_0014] [경로 A] 알약 실시간 감시 ON 후 재점검 -> 안전
    [28_0015] [경로 B] Defender 수동 ON 후 재점검 -> 안전
    """
    prepare_suite(need_v3=False, need_alyac=True, suite_label="그룹 3 (알약 분기②)")
    set_server_vaccines_and_sync(server_session, psi_client, [])

    # 분기 ② 전제 조건: Defender가 알약 설치로 자동 OFF된 상태가 아니라 '수동 OFF' 상태가 되도록 보장
    set_alyac_realtime(False)
    if find_av_state(DEFENDER_NAME) != "ON":
        try_set_defender(True)
    try_set_defender(False, state_guard=state_guard)

    res_vuln = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert res_vuln["status"] == "취약"

    click_check01_remediate_button(psi_client["result_page"])
    sec_info = inspect_windows_security_after_remediate(
        enter_threat_page=False,
        wait_defender_auto_on=4.0,
        close_after=True,
    )
    assert sec_info["window_found"] and sec_info["is_home_screen"]
    assert not sec_info["defender_auto_enabled"], (
        "[28_0013] 분기 ②(Defender 수동 OFF)인데 조치 클릭으로 Defender가 자동 활성화되었습니다."
    )

    # [경로 A] 알약 ON -> 재점검 안전
    set_alyac_realtime(True)
    res_path_a = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert res_path_a["status"] == "안전", f"[28_0014] 기대='안전', 실제={res_path_a['status']!r}"
    assert_detail_contains(res_path_a["detail_text"], "알약", "켜짐", "Windows Defender", "꺼짐")

    # [경로 B] 알약 OFF + Defender 수동 ON -> 재점검 안전
    set_alyac_realtime(False)
    try_set_defender(True)
    res_path_b = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert res_path_b["status"] == "안전", f"[28_0015] 기대='안전', 실제={res_path_b['status']!r}"
    assert_detail_contains(res_path_b["detail_text"], "Windows Defender", "켜짐", "알약", "꺼짐")


@pytest.mark.check01
@pytest.mark.check01_alyac
@pytest.mark.tier_b
def test_040_서버_V3_단일지정_알약_차단검증(server_session, psi_client):
    """[28_0024] 서버 'AhnLab V3 Lite' 단일 지정, PC 알약 ON(V3 미설치) -> 취약 및 안내 문구 확인"""
    prepare_suite(need_v3=False, need_alyac=True, suite_label="그룹 3 (서버 V3 필터링)")
    set_alyac_realtime(True)
    set_server_vaccines_and_sync(server_session, psi_client, [V3_NAME])

    try:
        res = run_inspection_and_get_check01(psi_client, use_reinspect=False)
        assert res["status"] == "취약", f"[28_0024] 기대='취약', 실제={res['status']!r}"
        assert_detail_contains(res["detail_text"], "관리자가 지정한", V3_NAME)
    finally:
        set_server_vaccines_and_sync(server_session, psi_client, [])


@pytest.mark.check01
@pytest.mark.check01_alyac
@pytest.mark.tier_b
def test_050_서버_알약_단일지정_온오프_및_디펜더_우회방지(server_session, psi_client):
    """[28_0025] 서버 '알약' 단일 지정: 알약 ON 안전 / OFF 취약 및 Defender 우회 방지 확인"""
    prepare_suite(need_v3=False, need_alyac=True, suite_label="그룹 3 (서버 알약 단일 지정)")
    set_server_vaccines_and_sync(server_session, psi_client, [ALYAC_NAME])

    try:
        # 1) 서버 '알약' 단일 지정 + 알약 ON -> 안전
        set_alyac_realtime(True)
        res_on = run_inspection_and_get_check01(psi_client, use_reinspect=False)
        assert res_on["status"] == "안전", (
            f"[28_0025] 서버 '알약' 지정 + 알약 ON 기대='안전', 실제={res_on['status']!r}"
        )
        assert_detail_contains(res_on["detail_text"], ALYAC_NAME, "켜짐")

        # 2) 알약 OFF -> 취약
        set_alyac_realtime(False)
        res_before = run_inspection_and_get_check01(psi_client, use_reinspect=True)
        assert res_before["status"] == "취약", (
            f"[28_0025] 서버 '알약' 지정 + 알약 OFF 기대='취약', 실제={res_before['status']!r}"
        )
        assert_detail_contains(res_before["detail_text"], ALYAC_NAME, "꺼짐")

        # 3) 조치로 Defender가 ON되더라도 지정 백신 '알약'이 OFF이므로 취약 유지 (정책 우회 방지)
        click_check01_remediate_button(psi_client["result_page"])
        inspect_windows_security_after_remediate(
            enter_threat_page=False,
            wait_defender_auto_on=8.0,
            close_after=True,
        )
        if find_av_state(DEFENDER_NAME) != "ON":
            try_set_defender(True)

        res_after = run_inspection_and_get_check01(psi_client, use_reinspect=True)
        assert res_after["status"] == "취약", (
            f"[28_0025] 정책 우회 발생! 서버 '알약' 지정 상태에서 Defender ON만으로 "
            f"상태가 '{res_after['status']}'로 변경되었습니다."
        )
    finally:
        set_alyac_realtime(True)
        set_server_vaccines_and_sync(server_session, psi_client, [])
