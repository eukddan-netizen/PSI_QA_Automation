"""
[그룹 4: v3] 디펜더 + AhnLab V3 Lite 단독 최신 보안 패치 및 서버 정책 테스트
- 대상 TC: 29_0016 ~ 29_0018 (check_02_백신보안패치_TC.xlsx)
- 마지막 테스트 종료 시 schedule_final_av_cleanup()을 호출해 V3 제거 및 Defender 단독 원복을 수행합니다.
"""

import pytest

from tests.security_checks.check_01_바이러스백신.antivirus_controller import (
    ALYAC_NAME,
    V3_NAME,
)
from tests.security_checks.check_02_백신보안패치.conftest import (
    assert_detail_contains,
    prepare_suite,
    run_inspection_and_get_check02,
    schedule_final_av_cleanup,
    set_server_vaccines_and_sync,
)


@pytest.mark.check02
@pytest.mark.check02_v3
@pytest.mark.tier_b
def test_010_V3_단독_최신상태_안전검증(server_session, psi_client):
    """[29_0016] V3 단독 설치(항상 최신) + 서버 미지정 -> 안전 확인"""
    prepare_suite(need_v3=True, need_alyac=False, suite_label="그룹 4 (디펜더 + V3)")
    set_server_vaccines_and_sync(server_session, psi_client, [])

    res = run_inspection_and_get_check02(psi_client, use_reinspect=True)
    assert res["status"] == "안전", f"[29_0016] 기대='안전', 실제={res['status']!r}"
    assert_detail_contains(res["detail_text"], V3_NAME, "Windows Defender", "최신 상태")


@pytest.mark.check02
@pytest.mark.check02_v3
@pytest.mark.tier_b
def test_020_서버_V3_단일지정_안전검증(server_session, psi_client):
    """[29_0017] 서버 'AhnLab V3 Lite' 단일 지정 + V3 최신 -> 안전 확인"""
    prepare_suite(need_v3=True, need_alyac=False, suite_label="그룹 4 (서버 V3 단일 지정)")
    set_server_vaccines_and_sync(server_session, psi_client, [V3_NAME])

    try:
        res = run_inspection_and_get_check02(psi_client, use_reinspect=False)
        assert res["status"] == "안전", f"[29_0017] 기대='안전', 실제={res['status']!r}"
        assert_detail_contains(res["detail_text"], V3_NAME, "최신 상태")
    finally:
        set_server_vaccines_and_sync(server_session, psi_client, [])


@pytest.mark.check02
@pytest.mark.check02_v3
@pytest.mark.tier_b
def test_030_서버_알약_단일지정_V3만설치_점검불가(server_session, psi_client):
    """[29_0018] 서버 '알약' 단일 지정, PC V3만 설치(알약 미설치) -> 점검불가 확인 후 최종 원복"""
    prepare_suite(need_v3=True, need_alyac=False, suite_label="그룹 4 (서버 알약 필터링)")
    set_server_vaccines_and_sync(server_session, psi_client, [ALYAC_NAME])

    try:
        res = run_inspection_and_get_check02(psi_client, use_reinspect=False)
        assert res["status"] == "점검불가", f"[29_0018] 기대='점검불가', 실제={res['status']!r}"
        assert_detail_contains(res["detail_text"], "관리자가 지정한", "설치되어 있지 않아")
    finally:
        schedule_final_av_cleanup()
        set_server_vaccines_and_sync(server_session, psi_client, [])
