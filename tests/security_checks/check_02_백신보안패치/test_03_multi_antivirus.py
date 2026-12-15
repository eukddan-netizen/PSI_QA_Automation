"""
[그룹 3: multi] 디펜더 + 알약 + V3 복수 백신 OR 로직 및 서버 지정 정책 테스트
- 대상 TC: 29_0009 ~ 29_0015 (check_02_백신보안패치_TC.xlsx)
"""

import pytest

from tests.security_checks.check_01_바이러스백신.antivirus_controller import (
    ALYAC_NAME,
    V3_NAME,
    ensure_alyac_outdated,
    update_alyac_db,
)
from tests.security_checks.check_02_백신보안패치.conftest import (
    assert_detail_contains,
    prepare_suite,
    run_inspection_and_get_check02,
    set_server_vaccines_and_sync,
)


@pytest.mark.check02
@pytest.mark.check02_multi
@pytest.mark.tier_b
def test_010_복수백신_혼합상태_AND로직_및_서버정책_검증(server_session, psi_client):
    """
    [29_0009] (V3 최신, 알약 업데이트 필요) + 서버 미지정 -> 취약 (AND 로직: 1개라도 미최신이면 취약)
    [29_0010] (V3 최신, 알약 업데이트 필요) + 서버 'AhnLab V3 Lite' 단일 지정 -> 안전 (지정 백신 V3만 점검)
    [29_0011] (V3 최신, 알약 업데이트 필요) + 서버 '알약' 단일 지정 -> 취약 (V3 최신 우회 방지)
    [29_0012] (V3 최신, 알약 업데이트 필요) + 서버 ['AhnLab V3 Lite', '알약'] 복수 지정 -> 취약 (복수 지정 AND 로직)
    """
    prepare_suite(need_v3=True, need_alyac=True, suite_label="그룹 3 (디펜더 + 알약 + V3 혼합)")
    ensure_alyac_outdated()

    try:
        # 29_0009: 서버 미지정 + V3 최신 + 알약 구버전 -> 취약 (설치된 백신 중 최신 상태가 아닌 백신이 있습니다.)
        set_server_vaccines_and_sync(server_session, psi_client, [])
        r09 = run_inspection_and_get_check02(psi_client, use_reinspect=True)
        assert r09["status"] == "취약", (
            f"[29_0009] 복수 백신 혼합(V3 최신, 알약 구버전) 기대='취약'(AND 로직), 실제={r09['status']!r}"
        )
        assert_detail_contains(r09["detail_text"], V3_NAME, "최신 상태", ALYAC_NAME, "업데이트 필요")

        # 29_0010: 서버 'AhnLab V3 Lite' 단일 지정 -> 안전 (미지정 알약 구버전 무시)
        set_server_vaccines_and_sync(server_session, psi_client, [V3_NAME])
        r10 = run_inspection_and_get_check02(psi_client, use_reinspect=False)
        assert r10["status"] == "안전", (
            f"[29_0010] 서버 'V3' 단일 지정 기대='안전', 실제={r10['status']!r}"
        )
        assert_detail_contains(r10["detail_text"], V3_NAME, "최신 상태")

        # 29_0011: 서버 '알약' 단일 지정 -> 취약 (V3가 최신이어도 지정 백신 알약이 구버전)
        set_server_vaccines_and_sync(server_session, psi_client, [ALYAC_NAME])
        r11 = run_inspection_and_get_check02(psi_client, use_reinspect=False)
        assert r11["status"] == "취약", (
            f"[29_0011] 서버 '알약' 단일 지정(알약 구버전) 기대='취약', 실제={r11['status']!r}"
        )
        assert_detail_contains(r11["detail_text"], ALYAC_NAME, "업데이트 필요")

        # 29_0012: 서버 ['AhnLab V3 Lite', '알약'] 복수 지정 -> 취약 (지정 백신 중 알약이 업데이트 필요)
        set_server_vaccines_and_sync(server_session, psi_client, [V3_NAME, ALYAC_NAME])
        r12 = run_inspection_and_get_check02(psi_client, use_reinspect=False)
        assert r12["status"] == "취약", (
            f"[29_0012] 서버 복수 지정(V3 최신, 알약 구버전) 기대='취약'(AND 로직), 실제={r12['status']!r}"
        )
        assert_detail_contains(r12["detail_text"], V3_NAME, "최신 상태", ALYAC_NAME, "업데이트 필요")
    finally:
        set_server_vaccines_and_sync(server_session, psi_client, [])


@pytest.mark.check02
@pytest.mark.check02_multi
@pytest.mark.tier_b
def test_020_복수백신_전체최신_및_미존재지정_점검불가(server_session, psi_client):
    """
    [29_0013] 알약 업데이트 후 3개 백신 모두 최신 + 서버 미지정 -> 안전
    [29_0014] 3개 백신 모두 최신 + 서버 ['AhnLab V3 Lite', '알약'] 복수 지정 -> 안전
    [29_0015] 3개 백신 모두 최신 + 서버 'test' 미존재 백신 지정 -> 점검불가
    """
    prepare_suite(need_v3=True, need_alyac=True, suite_label="그룹 3 (디펜더 + 알약 + V3 전체 최신)")
    update_alyac_db(timeout=600.0)

    try:
        # 29_0013: 서버 미지정 + 3개 백신 모두 최신 -> 안전
        set_server_vaccines_and_sync(server_session, psi_client, [])
        r13 = run_inspection_and_get_check02(psi_client, use_reinspect=True)
        assert r13["status"] == "안전", f"[29_0013] 기대='안전', 실제={r13['status']!r}"
        assert_detail_contains(r13["detail_text"], "Windows Defender", V3_NAME, ALYAC_NAME, "최신 상태")

        # 29_0014: 서버 복수 지정 + 전원 최신 -> 안전
        set_server_vaccines_and_sync(server_session, psi_client, [V3_NAME, ALYAC_NAME])
        r14 = run_inspection_and_get_check02(psi_client, use_reinspect=False)
        assert r14["status"] == "안전", f"[29_0014] 기대='안전', 실제={r14['status']!r}"

        # 29_0015: 3개 모두 최신이어도 미존재 백신 'test' 지정 -> 점검불가
        set_server_vaccines_and_sync(server_session, psi_client, ["test"])
        r15 = run_inspection_and_get_check02(psi_client, use_reinspect=False)
        assert r15["status"] == "점검불가", f"[29_0015] 기대='점검불가', 실제={r15['status']!r}"
        assert_detail_contains(r15["detail_text"], "관리자가 지정한", "설치되어 있지 않아")
    finally:
        set_server_vaccines_and_sync(server_session, psi_client, [])
