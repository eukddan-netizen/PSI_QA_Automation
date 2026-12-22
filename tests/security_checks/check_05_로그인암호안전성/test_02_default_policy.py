"""
[그룹 2~3: default] 기본 정책(최소 9자 · 아이디 포함 검사 ON) 안전/취약 판정 및 감점 연동 테스트
- 대상 TC: 32_0008 ~ 32_0017 (check_05_로그인암호안전성_TC.xlsx)
"""

import pytest

from tests.security_checks.check_05_로그인암호안전성.conftest import (
    CHECK_NUM,
    INSUFFICIENT_9_SNIPPETS,
    STRONG_VARIANTS,
    TOO_SHORT_9_SNIPPETS,
    assert_detail_contains,
    assert_detail_matches_any,
    calc_expected_score_delta,
    ensure_base_server_policy,
    get_server_policy_score_map,
    run_inspection_and_get_check05,
)
from tests.security_checks.check_05_로그인암호안전성.password_controller import (
    SAFE_SAMPLE_PASSWORDS,
    ensure_default_password,
    set_windows_password,
)


@pytest.mark.check05
@pytest.mark.check05_default
@pytest.mark.tier_b
def test_010_기본9자정책_3종조합4개_및_4종공백_안전판정(server_session, psi_client):
    """
    기본 9자 정책: 3종 조합 4개, 4종 조합 및 공백 포함 암호 '안전' 판정 검증

    [32_0008] 3종(소+대+특) + 9자 이상: qweQWE!@# -> 안전
    [32_0009] 3종(소+대+숫) + 9자 이상: qweQWE123 -> 안전
    [32_0010] 3종(소+특+숫) + 9자 이상: qwe!@#123 -> 안전
    [32_0011] 3종(대+특+숫) + 9자 이상: QWE!@#123 -> 안전
    [32_0012] 4종(소+대+숫+특) + 9자 이상 및 '그 외 문자'(공백 포함) -> 안전
    """
    ensure_base_server_policy(
        server_session,
        psi_client,
        save_password=False,
        min_len_8=False,
        skip_username=False,
        win_login_action=False,
    )

    cases = [
        ("32_0008", "소+대+특", SAFE_SAMPLE_PASSWORDS["lower_upper_special"]),
        ("32_0009", "소+대+숫", SAFE_SAMPLE_PASSWORDS["lower_upper_digit"]),
        ("32_0010", "소+특+숫", SAFE_SAMPLE_PASSWORDS["lower_special_digit"]),
        ("32_0011", "대+특+숫", SAFE_SAMPLE_PASSWORDS["upper_special_digit"]),
        ("32_0012a", "4종(소+대+숫+특)", SAFE_SAMPLE_PASSWORDS["all_four"]),
        ("32_0012b", "공백('그 외 문자') 포함", SAFE_SAMPLE_PASSWORDS["with_space"]),
    ]

    try:
        for idx, (tc_id, label, pwd) in enumerate(cases):
            set_windows_password(pwd)
            res = run_inspection_and_get_check05(psi_client, password=pwd, use_reinspect=(idx > 0))
            assert res["status"] == "안전", (
                f"[{tc_id}] {label} 기대='안전', 실제={res['status']!r} (상세={res['detail_text']!r})"
            )
            assert res["has_detail_button"] and not res["has_action_button"], (
                f"[{tc_id}] 안전 판정 시 '상세보기' 버튼만 노출되어야 합니다."
            )
            assert_detail_matches_any(res["detail_text"], STRONG_VARIANTS)
    finally:
        ensure_default_password()


@pytest.mark.check05
@pytest.mark.check05_default
@pytest.mark.tier_b
def test_020_기본9자정책_8자길이부족_우선순위_및_감점연동(server_session, psi_client):
    """
    기본 9자 정책: 8자 길이 부족 경계, 길이 우선순위 판정 및 서버 배점 감점 검증

    [32_0013] 최소 9자 정책에서 3종 이상 + 8자(경계값, 1자 부족) -> 취약 + '암호의 길이가 너무 짧습니다. ... 9자 이상'
    [32_0014] 2종 조합 + 8자(길이 부족 + 조합 부족 동시) -> 길이 조건 우선 판정('암호의 길이가 너무 짧습니다.')
    [32_0017] 안전 -> 취약 전환 시 상단 취약 건수 +1 및 서버 5번 배점만큼 감점 일치 검증
    """
    ensure_base_server_policy(
        server_session,
        psi_client,
        save_password=False,
        min_len_8=False,
        skip_username=False,
        win_login_action=False,
    )

    try:
        # 안전 기준 스냅샷 확보
        safe_pw = SAFE_SAMPLE_PASSWORDS["lower_upper_special"]
        set_windows_password(safe_pw)
        res_safe = run_inspection_and_get_check05(psi_client, password=safe_pw, use_reinspect=True)
        assert res_safe["status"] == "안전"

        score_map = get_server_policy_score_map(server_session, psi_client)
        item5_score = score_map[CHECK_NUM]

        # [32_0013] 8자 3종 이상 (최소 9자 미만 경계값)
        pw_len8_3cat = "Qwe123!@"
        set_windows_password(pw_len8_3cat)
        res_short = run_inspection_and_get_check05(psi_client, password=pw_len8_3cat, use_reinspect=True)
        assert res_short["status"] == "취약", f"[32_0013] 기대='취약', 실제={res_short['status']!r}"
        assert res_short["has_action_button"], "[32_0013] 취약 시 '조치' 버튼이 노출되어야 합니다."
        assert_detail_contains(res_short["detail_text"], *TOO_SHORT_9_SNIPPETS)

        # [32_0017] 안전 -> 취약 감점 연동 검증
        expected_delta = calc_expected_score_delta(res_safe["rows"], res_short["rows"], score_map)
        actual_delta = res_short["stats"]["score_num"] - res_safe["stats"]["score_num"]
        assert res_short["stats"]["vulnerable_num"] >= res_safe["stats"]["vulnerable_num"] + 1, (
            f"[32_0017] 상단 취약 건수 미증가: "
            f"{res_safe['stats']['vulnerable_num']} -> {res_short['stats']['vulnerable_num']}"
        )
        assert actual_delta == expected_delta and actual_delta <= -item5_score, (
            f"[32_0017] 감점 불일치: 기대={expected_delta:+d}점(5번 배점={item5_score}점), "
            f"실제={res_safe['stats']['score_num']}->{res_short['stats']['score_num']} ({actual_delta:+d}점)"
        )

        # [32_0014] 8자 2종 (길이 부족 + 조합 부족 동시 -> 길이 부족 우선 판정)
        pw_len8_2cat = "Qweqweqw"
        set_windows_password(pw_len8_2cat)
        res_both = run_inspection_and_get_check05(psi_client, password=pw_len8_2cat, use_reinspect=True)
        assert res_both["status"] == "취약", f"[32_0014] 기대='취약', 실제={res_both['status']!r}"
        assert_detail_contains(res_both["detail_text"], *TOO_SHORT_9_SNIPPETS)
    finally:
        ensure_default_password()


@pytest.mark.check05
@pytest.mark.check05_default
@pytest.mark.tier_b
def test_030_기본9자정책_2종6개_및_1종4개_문자조합부족_취약판정(server_session, psi_client):
    """
    기본 9자 정책: 9자 이상 2종 조합(6개)·1종 조합(4개) 문자 조합 부족 '취약' 판정 검증

    [32_0015] 9자 이상 + 2가지 조합 6종 모두 -> 취약 + '문자 조합이 부족합니다. ... 9자 이상'
    [32_0016] 9자 이상 + 1가지 조합 4종 모두 -> 취약 + '문자 조합이 부족합니다. ... 9자 이상'
    """
    ensure_base_server_policy(
        server_session,
        psi_client,
        save_password=False,
        min_len_8=False,
        skip_username=False,
        win_login_action=False,
    )

    insufficient_cases = [
        # 2가지 조합 6종 (32_0015)
        ("32_0015", "2종(소+대)", "Qweqweqwe"),
        ("32_0015", "2종(소+특)", "qweqwe!@#"),
        ("32_0015", "2종(소+숫)", "qweqwe123"),
        ("32_0015", "2종(대+특)", "QWEQWE!@#"),
        ("32_0015", "2종(대+숫)", "QWEQWE123"),
        ("32_0015", "2종(특+숫)", "!@#!@#123"),
        # 1가지 조합 4종 (32_0016)
        ("32_0016", "1종(소문자)", "qweqweqwe"),
        ("32_0016", "1종(대문자)", "QWEQWEQWE"),
        ("32_0016", "1종(특수문자)", "!@#!@#!@#"),
        ("32_0016", "1종(숫자)", "123123123"),
    ]

    try:
        for tc_id, label, pwd in insufficient_cases:
            set_windows_password(pwd)
            res = run_inspection_and_get_check05(psi_client, password=pwd, use_reinspect=True)
            assert res["status"] == "취약", (
                f"[{tc_id}] {label} 기대='취약', 실제={res['status']!r} (상세={res['detail_text']!r})"
            )
            assert res["has_action_button"], f"[{tc_id}] {label} 취약 시 '조치' 버튼 노출 필요"
            assert_detail_contains(res["detail_text"], *INSUFFICIENT_9_SNIPPETS)
    finally:
        ensure_default_password()
