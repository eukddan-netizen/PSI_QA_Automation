"""
[그룹 1: defender] Windows Defender 단독 최신 보안 패치 및 서버 미존재 백신 점검불가 테스트
- 대상 TC: 29_0001 ~ 29_0003 (check_02_백신보안패치_TC.xlsx)
"""

import pytest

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
@pytest.mark.check02_defender
@pytest.mark.tier_b
def test_010_디펜더_단독_최신상태_안전검증(server_session, psi_client):
    """[29_0001] Defender 단독 (서버 미지정) -> 안전 및 'Windows Defender 업데이트 상태: 최신 상태' 확인"""
    prepare_suite(need_v3=False, need_alyac=False, suite_label="그룹 1 (Defender 단독)")
    set_server_vaccines_and_sync(server_session, psi_client, [])

    res = run_inspection_and_get_check02(psi_client)
    assert res["status"] == "안전", f"[29_0001] 기대='안전', 실제={res['status']!r}"
    assert_detail_contains(res["detail_text"], "Windows Defender", "최신 상태")


@pytest.mark.check02
@pytest.mark.check02_defender
@pytest.mark.tier_b
def test_020_서버_미존재백신_점검불가_해제_및_점수연동(server_session, psi_client):
    """
    서버 미존재 백신('test') 등록 점검불가·해제 안전 전환 및 배점 가감 검증

    [29_0002] 서버 지정 백신 'test'(미존재) 등록 -> 점검불가, 안내 문구, 점검불가 건수 증가 및 배점 감점 확인
    [29_0003] 서버 지정 백신 해제 저장 후 클라이언트 재점검 -> 즉시 안전 전환, 점검불가 건수 감소 및 배점 가점 확인
    """
    prepare_suite(need_v3=False, need_alyac=False, suite_label="그룹 1 (Defender 단독 + 서버 정책)")

    set_server_vaccines_and_sync(server_session, psi_client, [])
    res_base = run_inspection_and_get_check02(psi_client, use_reinspect=True)
    assert res_base["status"] == "안전", f"[기준] 기대='안전', 실제={res_base['status']!r}"

    score_map = get_server_policy_score_map(server_session, psi_client)
    item2_score = score_map[CHECK_NUM]
    print(f">>> [29_0002] 서버 정책 2번 항목 배점: {item2_score}점 (1번 배점: {score_map.get(1)}점)")

    try:
        # 29_0002: 서버에 미존재 백신 "test" 등록 -> 정책 동기화(재실행) -> 점검불가 + 감점
        set_server_vaccines_and_sync(server_session, psi_client, ["test"])
        res_unable = run_inspection_and_get_check02(psi_client, use_reinspect=False)
        assert res_unable["status"] == "점검불가", (
            f"[29_0002] 기대='점검불가', 실제={res_unable['status']!r}"
        )
        assert_detail_contains(res_unable["detail_text"], "관리자가 지정한", "설치되어 있지 않아")

        expected_drop = calc_expected_score_delta(res_base["rows"], res_unable["rows"], score_map)
        actual_drop = res_unable["stats"]["score_num"] - res_base["stats"]["score_num"]
        assert res_unable["stats"]["cannot_check_num"] >= res_base["stats"]["cannot_check_num"] + 1, (
            f"[29_0002] 상단 점검불가 건수가 증가하지 않았습니다: "
            f"{res_base['stats']['cannot_check_num']} -> {res_unable['stats']['cannot_check_num']}"
        )
        assert actual_drop == expected_drop and actual_drop <= -item2_score, (
            f"[29_0002] 안전->점검불가 감점 불일치: 기대변화={expected_drop:+d}점(2번 배점={item2_score}점), "
            f"실제={res_base['stats']['score_num']}->{res_unable['stats']['score_num']} ({actual_drop:+d}점)"
        )

        # 29_0003: 서버 지정 해제 -> 정책 동기화(재실행) -> 즉시 안전 복구 + 가점
        set_server_vaccines_and_sync(server_session, psi_client, [])
        res_safe = run_inspection_and_get_check02(psi_client, use_reinspect=False)
        assert res_safe["status"] == "안전", f"[29_0003] 기대='안전', 실제={res_safe['status']!r}"
        assert_detail_contains(res_safe["detail_text"], "Windows Defender", "최신 상태")

        expected_gain = calc_expected_score_delta(res_unable["rows"], res_safe["rows"], score_map)
        actual_gain = res_safe["stats"]["score_num"] - res_unable["stats"]["score_num"]
        assert res_safe["stats"]["cannot_check_num"] <= res_unable["stats"]["cannot_check_num"] - 1, (
            f"[29_0003] 상단 점검불가 건수가 감소하지 않았습니다: "
            f"{res_unable['stats']['cannot_check_num']} -> {res_safe['stats']['cannot_check_num']}"
        )
        assert actual_gain == expected_gain and actual_gain >= item2_score, (
            f"[29_0003] 점검불가->안전 가점 불일치: 기대변화={expected_gain:+d}점(2번 배점={item2_score}점), "
            f"실제={res_unable['stats']['score_num']}->{res_safe['stats']['score_num']} ({actual_gain:+d}점)"
        )
    finally:
        set_server_vaccines_and_sync(server_session, psi_client, [])
