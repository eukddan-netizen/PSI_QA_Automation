"""
[그룹 1: 90day] 기본 90일(분기) 정책 안전·취약 판정, 90일 경계값(정확히 90일 포함),
120일 비교 기준 및 서버 배점 감점 테스트
- 대상 TC: 32_0001 ~ 32_0005 (check_06_로그인암호분기변경_TC.xlsx)
"""

import pytest

from tests.security_checks.check_06_로그인암호분기변경.conftest import (
    CHECK_NUM,
    MSG_90_SAFE_COMPACT,
    MSG_90_VULN_COMPACT,
    assert_detail_compact_contains,
    calc_expected_score_delta,
    ensure_base_server_policy,
    format_row_diffs,
    get_server_policy_score_map,
    run_inspection_and_get_check06,
)
from tests.security_checks.check_06_로그인암호분기변경.password_age_controller import (
    CHECK06_SAFE_PW_A,
    set_password_age,
)


@pytest.mark.check06
@pytest.mark.check06_90day
@pytest.mark.tier_b
def test_010_기본90일_안전_0일_및_정확히90일경계(server_session, psi_client):
    """
    기본 90일 정책(반기 OFF): 당일(0일) 및 90일 이내 경계(89일 23시간 50분) '안전' 검증

    [32_0001] 90일 기준(반기 OFF) + 당일 변경(0일 경과) -> '안전' + '암호를 변경한 지 3개월이 되지 않았습니다.' + '상세보기'
    [32_0002] 90일 기준(반기 OFF) + 정확히 90일 이내 경계(89일 23시간 50분) -> '안전' + '상세보기'
    """
    ensure_base_server_policy(
        server_session,
        psi_client,
        half_year_cycle=False,
        save_password=False,
        win_login_action=False,
    )

    # [32_0001] 0일 경과 안전
    set_password_age(days=0, password=CHECK06_SAFE_PW_A)
    res_0d = run_inspection_and_get_check06(
        psi_client,
        password=CHECK06_SAFE_PW_A,
        use_reinspect=False,
    )
    assert res_0d["status"] == "안전", f"[32_0001] 0일 경과 기대='안전', 실제={res_0d['status']!r}"
    assert res_0d["has_detail_button"] and not res_0d["has_action_button"], (
        "[32_0001] 안전 시 '상세보기' 버튼만 노출되어야 합니다."
    )
    assert_detail_compact_contains(res_0d["detail_text"], MSG_90_SAFE_COMPACT)

    # [32_0002] 정확히 90일 이내 경계값 (점검 수행 시간 여유 10분 확보: 89일 23시간 50분)
    set_password_age(days=89, hours=23, minutes=50, password=CHECK06_SAFE_PW_A)
    res_90d = run_inspection_and_get_check06(
        psi_client,
        password=CHECK06_SAFE_PW_A,
        use_reinspect=True,
    )
    assert res_90d["status"] == "안전", (
        f"[32_0002] 90일 이내 경계 기대='안전', 실제={res_90d['status']!r} (상세={res_90d['detail_text']!r})"
    )
    assert res_90d["has_detail_button"] and not res_90d["has_action_button"], (
        "[32_0002] 정확히 90일 안전 시 '상세보기' 버튼만 노출되어야 합니다."
    )
    assert_detail_compact_contains(res_90d["detail_text"], MSG_90_SAFE_COMPACT)


@pytest.mark.check06
@pytest.mark.check06_90day
@pytest.mark.tier_b
def test_020_기본90일_취약_90일초과경계_120일비교기준_및_감점(server_session, psi_client):
    """
    기본 90일 정책: 90일 초과 경계(90일 1시간)·120일 '취약' 및 서버 배점 감점 검증

    [32_0003] 90일 기준(반기 OFF) + 90일 초과 경계(90일 1시간) -> '취약' + '암호를 변경한 지 3개월이 넘었습니다.' + '조치'
    [32_0004] 90일 기준(반기 OFF) + 120일 경과 -> '취약' (후속 그룹 2·3 동일 120일 상태 재사용)
    [32_0005] 안전 -> 취약 전환 시 상단 '취약' 건수 +1 및 서버 6번 항목 배점만큼 감점 일치 검증
    """
    ensure_base_server_policy(
        server_session,
        psi_client,
        half_year_cycle=False,
        save_password=False,
        win_login_action=False,
    )

    # 기준 안전 스냅샷 (skip_modal=True로 5번 상태 고정 -> 6번 단독 변동 비교)
    set_password_age(days=0, password=CHECK06_SAFE_PW_A)
    res_safe = run_inspection_and_get_check06(
        psi_client,
        password=CHECK06_SAFE_PW_A,
        use_reinspect=True,
        skip_modal=True,
    )
    assert res_safe["status"] == "안전", f"[32_0005 사전] 기대='안전', 실제={res_safe['status']!r}"

    score_map = get_server_policy_score_map(server_session, psi_client)
    item6_score = score_map[CHECK_NUM]

    # [32_0003] 90일 초과 경계 (90일 1시간)
    set_password_age(days=90, hours=1, password=CHECK06_SAFE_PW_A)
    res_over90 = run_inspection_and_get_check06(
        psi_client,
        password=CHECK06_SAFE_PW_A,
        use_reinspect=True,
        skip_modal=True,
    )
    assert res_over90["status"] == "취약", (
        f"[32_0003] 90일 1시간 경과 기대='취약', 실제={res_over90['status']!r} (상세={res_over90['detail_text']!r})"
    )
    assert res_over90["has_action_button"], "[32_0003] 90일 초과 취약 시 '조치' 버튼이 노출되어야 합니다."
    assert_detail_compact_contains(res_over90["detail_text"], MSG_90_VULN_COMPACT)

    # [32_0005] 안전 -> 취약 감점 연동 검증
    diffs = format_row_diffs(res_safe["rows"], res_over90["rows"])
    expected_delta = calc_expected_score_delta(res_safe["rows"], res_over90["rows"], score_map)
    actual_delta = res_over90["stats"]["score_num"] - res_safe["stats"]["score_num"]
    assert res_over90["stats"]["vulnerable_num"] >= res_safe["stats"]["vulnerable_num"] + 1, (
        f"[32_0005] 상단 취약 건수 미증가: "
        f"{res_safe['stats']['vulnerable_num']} -> {res_over90['stats']['vulnerable_num']} (변동={diffs})"
    )
    assert actual_delta == expected_delta and actual_delta <= -item6_score, (
        f"[32_0005] 6번 취약 감점 불일치: 기대={expected_delta:+d}점(6번 배점={item6_score}점), "
        f"실제={res_safe['stats']['score_num']}->{res_over90['stats']['score_num']} ({actual_delta:+d}점, 변동={diffs})"
    )

    # [32_0004] 120일 경과 (후속 그룹 2·3 비교 기준 상태 유지)
    set_password_age(days=120, password=CHECK06_SAFE_PW_A)
    res_120d = run_inspection_and_get_check06(
        psi_client,
        password=CHECK06_SAFE_PW_A,
        use_reinspect=True,
        skip_modal=True,
    )
    assert res_120d["status"] == "취약", (
        f"[32_0004] 120일 경과(90일 기준) 기대='취약', 실제={res_120d['status']!r}"
    )
    assert res_120d["has_action_button"]
    assert_detail_compact_contains(res_120d["detail_text"], MSG_90_VULN_COMPACT)
