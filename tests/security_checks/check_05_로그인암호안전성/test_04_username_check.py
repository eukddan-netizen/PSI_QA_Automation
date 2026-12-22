"""
[그룹 5: username] 서버 옵션 - 사용자 이름 포함 검사 (/openDebug flagCode3열 1073741824행 ON/OFF) 테스트
- 대상 TC: 32_0023 ~ 32_0028 (check_05_로그인암호안전성_TC.xlsx)
"""

import pytest

from pages.server.open_debug_page import AdminOpenDebugPage
from tests.security_checks.check_05_로그인암호안전성.conftest import (
    CONTAINS_USERNAME_VARIANTS,
    STRONG_VARIANTS,
    assert_detail_matches_any,
    ensure_base_server_policy,
    run_inspection_and_get_check05,
    set_deploy_option_and_sync,
)
from tests.security_checks.check_05_로그인암호안전성.password_controller import (
    ensure_default_password,
    get_current_username,
    set_windows_password,
)


def _swap_case_first_alpha(name: str) -> str:
    """사용자명에서 첫 영문자의 대소문자를 반전시켜 대소문자 구별 테스트용 문자열을 생성합니다."""
    for i, ch in enumerate(name):
        if ch.isalpha():
            flipped = ch.upper() if ch.islower() else ch.lower()
            return name[:i] + flipped + name[i + 1 :]
    return name


@pytest.mark.check05
@pytest.mark.check05_username
@pytest.mark.tier_b
def test_010_아이디포함검사_기본ON_포함취약_대소문자구별_우선순위_및_생략옵션_비교(server_session, psi_client):
    """
    아이디 포함 검사(flagCode3:1073741824) 기본 취약·대소문자 구별·우선순위 vs 생략 ON 비교

    [32_0023] flagCode3열 1073741824행 OFF(아이디 검사 ON) + 사용자명 포함(9자 이상 3종) -> 취약 ('암호에 사용자 이름이 들어 있습니다.')
    [32_0024] 대소문자가 다른 사용자명 문자열 포함(9자 이상 3종) -> 대소문자 구별에 따라 안전
    [32_0025] 사용자명 포함 + 9자 미만 동시 -> 사용자명 포함 우선 판정 확인
    [32_0026] /openDebug flagCode3열 1073741824행 ON(아이디 포함여부 검사X, 백->파->노) + 정책 동기화
    [32_0027] 아이디 검사 생략 ON + 동일 사용자명 포함 암호 -> 안전 (32_0023과 비교)
    [32_0028] /openDebug flagCode3열 1073741824행 OFF(노->빨->백) 원복 확인
    """
    code = AdminOpenDebugPage.FLAG_PW_SKIP_USERNAME_CODE
    col = AdminOpenDebugPage.FLAG_PW_SKIP_USERNAME_COL_IDX
    username = get_current_username()

    # 길이 >= 9, 대/소/숫/특 4종 모두 충족하면서 username 그대로 포함
    pw_with_user = f"{username}QWE!1a" if len(username) < 5 else f"{username}QWE!1"
    # 대소문자가 다른 username 문자열 포함
    pw_diff_case = f"{_swap_case_first_alpha(username)}qwe!1A"
    # username 포함 + 9자 미만 (username이 6자 이하인 경우)
    pw_user_short = f"{username}A!" if len(username) <= 6 else None

    ensure_base_server_policy(
        server_session,
        psi_client,
        save_password=False,
        min_len_8=False,
        skip_username=False,
        win_login_action=False,
    )

    try:
        # [32_0023] 아이디 검사 ON(기본) + 사용자명 포함 -> 취약
        set_windows_password(pw_with_user)
        res_user_vuln = run_inspection_and_get_check05(psi_client, password=pw_with_user, use_reinspect=False)
        assert res_user_vuln["status"] == "취약", (
            f"[32_0023] 사용자명 포함 기대='취약', 실제={res_user_vuln['status']!r}"
        )
        assert res_user_vuln["has_action_button"]
        assert_detail_matches_any(res_user_vuln["detail_text"], CONTAINS_USERNAME_VARIANTS)

        # [32_0024] 대소문자 구별 검증 (계정명과 대소문자 다른 문자열 포함 -> 안전)
        if _swap_case_first_alpha(username) != username:
            set_windows_password(pw_diff_case)
            res_case = run_inspection_and_get_check05(psi_client, password=pw_diff_case, use_reinspect=True)
            assert res_case["status"] == "안전", (
                f"[32_0024] 대소문자 불일치(구별) 기대='안전', 실제={res_case['status']!r} "
                f"(상세={res_case['detail_text']!r})"
            )
            assert_detail_matches_any(res_case["detail_text"], STRONG_VARIANTS)

        # [32_0025] 사용자명 포함 + 9자 미만 동시 시 판정 우선순위 확인
        if pw_user_short and len(pw_user_short) < 9:
            set_windows_password(pw_user_short)
            res_prio = run_inspection_and_get_check05(psi_client, password=pw_user_short, use_reinspect=True)
            assert res_prio["status"] == "취약", (
                f"[32_0025] 사용자명+길이부족 기대='취약', 실제={res_prio['status']!r}"
            )
            assert_detail_matches_any(res_prio["detail_text"], CONTAINS_USERNAME_VARIANTS)

        # [32_0026] flagCode3열 1073741824행 ON (아이디 검사 생략, 백->파->노)
        before_c, clicked_c, final_c = set_deploy_option_and_sync(
            server_session, psi_client, code, col, enabled=True, relaunch_client=True
        )
        assert before_c == "white", f"[32_0026] OFF 초기 기대색='white', 실제={before_c!r}"
        assert clicked_c == "blue", f"[32_0026] 클릭 직후 기대색='blue', 실제={clicked_c!r}"
        assert final_c == "yellow", f"[32_0026] 저장 후 기대색='yellow', 실제={final_c!r}"

        # [32_0027] 아이디 검사 생략 ON + 동일 사용자명 포함 암호 -> 안전
        set_windows_password(pw_with_user)
        res_user_safe = run_inspection_and_get_check05(psi_client, password=pw_with_user, use_reinspect=False)
        assert res_user_safe["status"] == "안전", (
            f"[32_0027] 아이디 검사 생략 ON 기대='안전', 실제={res_user_safe['status']!r} "
            f"(상세={res_user_safe['detail_text']!r})"
        )
        assert res_user_safe["has_detail_button"] and not res_user_safe["has_action_button"]
        assert_detail_matches_any(res_user_safe["detail_text"], STRONG_VARIANTS)
    finally:
        # [32_0028] flagCode3열 1073741824행 OFF 원복 (노->빨->백)
        off_before, off_clicked, off_final = set_deploy_option_and_sync(
            server_session, psi_client, code, col, enabled=False, relaunch_client=True
        )
        if off_before != off_final:
            assert off_before == "yellow", f"[32_0028] 해제 전 기대색='yellow', 실제={off_before!r}"
            assert off_clicked == "red", f"[32_0028] 재클릭 직후 기대색='red', 실제={off_clicked!r}"
            assert off_final == "white", f"[32_0028] 저장 후 해제 기대색='white', 실제={off_final!r}"
        ensure_default_password()
