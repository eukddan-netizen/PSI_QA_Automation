"""
[그룹 2: alyac] 디펜더 + 알약 [메인] 업데이트 필요 탐지, 서버 정책, 업데이트 후 안전 전환 및 점수 연동 테스트
- 대상 TC: 29_0004 ~ 29_0008 (check_02_백신보안패치_TC.xlsx)
- 실행 전략: 알약 신규 설치 직후('업데이트 필요') 상태에서 구버전 TC(29_0004~29_0006)를 먼저 수행한 뒤,
             알약 DB 업데이트를 실행하여 안전 전환·점수 가감·단일 지정 안전(29_0007~29_0008)을 검증합니다.
"""

import pytest

from tests.security_checks.check_01_바이러스백신.antivirus_controller import (
    ALYAC_NAME,
    V3_NAME,
    ensure_alyac_outdated,
    update_alyac_db,
)
from tests.security_checks.check_02_백신보안패치.conftest import (
    CHECK_NUM,
    assert_detail_contains,
    calc_expected_score_delta,
    get_server_policy_score_map,
    prepare_suite,
    run_inspection_and_get_check02,
    set_server_vaccines_and_sync,
)


@pytest.mark.check02
@pytest.mark.check02_alyac
@pytest.mark.tier_b
def test_010_알약_구버전_취약_및_상세보기전용_검증(server_session, psi_client):
    """[29_0004] 알약 신규 설치 직후(업데이트 필요) + 서버 미지정 -> 취약 및 '상세보기' 버튼 전용 확인"""
    prepare_suite(need_v3=False, need_alyac=True, suite_label="그룹 2 (디펜더 + 알약 [메인])")
    ensure_alyac_outdated()
    set_server_vaccines_and_sync(server_session, psi_client, [])

    res = run_inspection_and_get_check02(psi_client, use_reinspect=True)
    assert res["status"] == "취약", (
        f"[29_0004] 알약 업데이트 필요 상태 기대='취약', 실제={res['status']!r}"
    )
    assert_detail_contains(
        res["detail_text"],
        "Windows Defender",
        "최신 상태",
        ALYAC_NAME,
        "업데이트 필요",
    )


@pytest.mark.check02
@pytest.mark.check02_alyac
@pytest.mark.tier_b
def test_020_알약_구버전_서버정책_알약지정_취약_및_V3지정_점검불가(server_session, psi_client):
    """
    알약 구버전 상태에서 서버 '알약' 지정(취약 유지) 및 'V3' 지정(점검불가) 검증

    [29_0005] 서버 '알약' 단일 지정 + 알약 업데이트 필요 -> 취약 유지 (Defender 최신 우회 방지)
    [29_0006] 서버 'AhnLab V3 Lite' 단일 지정 + 알약 설치(V3 미설치) -> 점검불가
    """
    prepare_suite(need_v3=False, need_alyac=True, suite_label="그룹 2 (알약 구버전 + 서버 정책)")
    ensure_alyac_outdated()

    try:
        # 29_0005: 서버 '알약' 단일 지정 + 알약 구버전 -> 취약
        set_server_vaccines_and_sync(server_session, psi_client, [ALYAC_NAME])
        res_alyac = run_inspection_and_get_check02(psi_client, use_reinspect=False)
        assert res_alyac["status"] == "취약", (
            f"[29_0005] 서버 '알약' 지정 + 알약 구버전 기대='취약', 실제={res_alyac['status']!r}"
        )
        assert_detail_contains(res_alyac["detail_text"], ALYAC_NAME, "업데이트 필요")

        # 29_0006: 서버 'AhnLab V3 Lite' 단일 지정 (V3 미설치) -> 점검불가
        set_server_vaccines_and_sync(server_session, psi_client, [V3_NAME])
        res_v3_missing = run_inspection_and_get_check02(psi_client, use_reinspect=False)
        assert res_v3_missing["status"] == "점검불가", (
            f"[29_0006] 서버 'V3' 지정(V3 미설치) 기대='점검불가', 실제={res_v3_missing['status']!r}"
        )
        assert_detail_contains(res_v3_missing["detail_text"], "관리자가 지정한", "설치되어 있지 않아")
    finally:
        set_server_vaccines_and_sync(server_session, psi_client, [])


@pytest.mark.check02
@pytest.mark.check02_alyac
@pytest.mark.tier_b
def test_030_알약_업데이트후_안전전환_점수연동_및_단일지정_안전검증(server_session, psi_client):
    """
    알약 최신 DB 업데이트 후 안전 전환, 배점 가점 일치 및 '알약' 단일 지정 안전 검증

    [29_0007] 알약 최신 DB 업데이트 완료 후 재점검 -> 취약 -> 안전 전환 확인
    [29_0008] 취약 -> 안전 전환 시 서버(/pcsafeManage) 2번 항목 배점 가감 일치 + 서버 '알약' 단일 지정 안전 확인
    """
    prepare_suite(need_v3=False, need_alyac=True, suite_label="그룹 2 (알약 업데이트 -> 안전 & 점수)")
    ensure_alyac_outdated()
    set_server_vaccines_and_sync(server_session, psi_client, [])

    # 업데이트 전(취약) 스냅샷 확보
    res_vuln = run_inspection_and_get_check02(psi_client, use_reinspect=True)
    assert res_vuln["status"] == "취약", f"[29_0007 사전] 기대='취약', 실제={res_vuln['status']!r}"

    score_map = get_server_policy_score_map(server_session, psi_client)
    item2_score = score_map[CHECK_NUM]
    print(f">>> [29_0008] 서버 정책 2번 항목 배점: {item2_score}점")

    # 29_0007: 알약 최신 업데이트 실행 후 재점검 -> 안전
    update_alyac_db(timeout=600.0)
    res_safe = run_inspection_and_get_check02(psi_client, use_reinspect=True)
    assert res_safe["status"] == "안전", f"[29_0007] 업데이트 후 기대='안전', 실제={res_safe['status']!r}"
    assert_detail_contains(
        res_safe["detail_text"],
        "Windows Defender",
        ALYAC_NAME,
        "최신 상태",
    )

    # 29_0008 (1): 취약 -> 안전 점수 가점 및 취약 건수 감소 검증
    expected_gain = calc_expected_score_delta(res_vuln["rows"], res_safe["rows"], score_map)
    actual_gain = res_safe["stats"]["score_num"] - res_vuln["stats"]["score_num"]
    assert res_safe["stats"]["vulnerable_num"] <= res_vuln["stats"]["vulnerable_num"] - 1, (
        f"[29_0008] 상단 취약 건수가 감소하지 않았습니다: "
        f"{res_vuln['stats']['vulnerable_num']} -> {res_safe['stats']['vulnerable_num']}"
    )
    assert actual_gain == expected_gain and actual_gain >= item2_score, (
        f"[29_0008] 취약->안전 가점 불일치: 기대변화={expected_gain:+d}점(2번 배점={item2_score}점), "
        f"실제={res_vuln['stats']['score_num']}->{res_safe['stats']['score_num']} ({actual_gain:+d}점)"
    )

    # 29_0008 (2): 서버 '알약' 단일 지정 + 알약 최신 상태 -> 안전
    try:
        set_server_vaccines_and_sync(server_session, psi_client, [ALYAC_NAME])
        res_policy_safe = run_inspection_and_get_check02(psi_client, use_reinspect=False)
        assert res_policy_safe["status"] == "안전", (
            f"[29_0008] 서버 '알약' 지정 + 알약 최신 기대='안전', 실제={res_policy_safe['status']!r}"
        )
        assert_detail_contains(res_policy_safe["detail_text"], ALYAC_NAME, "최신 상태")
    finally:
        set_server_vaccines_and_sync(server_session, psi_client, [])
