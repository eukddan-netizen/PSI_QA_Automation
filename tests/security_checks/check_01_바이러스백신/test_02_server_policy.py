"""
[그룹 2: server] 서버 백신 정책 등록/삭제 및 보안 점수 연동 테스트
- 대상 TC: 28_0027 ~ 28_0029 (PSI_TC_antivirus_v2.xlsx)
"""

import pytest

from tests.security_checks.check_01_바이러스백신.conftest import (
    CHECK_NUM,
    assert_detail_contains,
    calc_expected_score_delta,
    get_server_policy_score_map,
    prepare_suite,
    run_inspection_and_get_check01,
    set_server_vaccines_and_sync,
)


@pytest.mark.check01
@pytest.mark.check01_server
@pytest.mark.tier_b
def test_010_서버_미설치백신_등록해제_및_점수연동(server_session, psi_client):
    """
    서버 미존재 백신('test') 등록 취약·해제 안전 전환 및 서버 배점 점수 연동 검증

    [28_0027] 서버 지정 백신 'test'(미존재) 등록 -> 취약 및 지정 백신 안내 문구 확인
    [28_0028] 서버 지정 백신 해제 저장 후 클라이언트 재점검 -> 즉시 안전 전환 확인
    [28_0029] 안전/취약 상태 전환 시 서버(/pcsafeManage) 설정 배점과 상단 점수/건수 가감 일치 확인
    """
    prepare_suite(need_v3=False, need_alyac=False, suite_label="그룹 2 (서버 정책 & 점수)")

    set_server_vaccines_and_sync(server_session, psi_client, [])
    res_base = run_inspection_and_get_check01(psi_client, use_reinspect=True)
    assert res_base["status"] == "안전", f"[기준] 기대='안전', 실제={res_base['status']!r}"
    score_map = get_server_policy_score_map(server_session, psi_client)
    item1_score = score_map[CHECK_NUM]
    print(f">>> [28_0029] 서버 정책 1번 항목 배점: {item1_score}점 (2번 배점: {score_map.get(2)}점)")

    # 28_0027: 서버에 미존재 백신 "test" 등록 -> 정책 동기화(재실행) -> 취약
    set_server_vaccines_and_sync(server_session, psi_client, ["test"])
    res_vuln = run_inspection_and_get_check01(psi_client, use_reinspect=False)
    assert res_vuln["status"] == "취약", f"[28_0027] 기대='취약', 실제={res_vuln['status']!r}"
    assert_detail_contains(res_vuln["detail_text"], "관리자가 지정한", "test")

    # 28_0029: 안전 -> 취약 감점 검증
    expected_drop = calc_expected_score_delta(res_base["rows"], res_vuln["rows"], score_map)
    actual_drop = res_vuln["stats"]["score_num"] - res_base["stats"]["score_num"]
    assert res_vuln["stats"]["vulnerable_num"] >= res_base["stats"]["vulnerable_num"] + 1
    assert actual_drop == expected_drop and actual_drop <= -item1_score, (
        f"[28_0029] 안전->취약 감점 불일치: 기대변화={expected_drop:+d}점(1번 배점={item1_score}점), "
        f"실제={res_base['stats']['score_num']}->{res_vuln['stats']['score_num']} ({actual_drop:+d}점)"
    )

    # 28_0028: 서버 지정 해제 -> 정책 동기화(재실행) -> 즉시 안전 전환
    set_server_vaccines_and_sync(server_session, psi_client, [])
    res_safe = run_inspection_and_get_check01(psi_client, use_reinspect=False)
    assert res_safe["status"] == "안전", f"[28_0028] 기대='안전', 실제={res_safe['status']!r}"

    # 28_0029: 취약 -> 안전 가점 검증
    expected_gain = calc_expected_score_delta(res_vuln["rows"], res_safe["rows"], score_map)
    actual_gain = res_safe["stats"]["score_num"] - res_vuln["stats"]["score_num"]
    assert res_safe["stats"]["vulnerable_num"] <= res_vuln["stats"]["vulnerable_num"] - 1
    assert actual_gain == expected_gain and actual_gain >= item1_score, (
        f"[28_0029] 취약->안전 가점 불일치: 기대변화={expected_gain:+d}점(1번 배점={item1_score}점), "
        f"실제={res_vuln['stats']['score_num']}->{res_safe['stats']['score_num']} ({actual_gain:+d}점)"
    )
