"""
[그룹 7: cleanup] 테스트 종료 및 환경 원복(계정 비밀번호 47tfhn · 서버 옵션 복구) 검증
- 대상 TC: 32_0038 (check_05_로그인암호안전성_TC.xlsx)
"""

import pytest

from pages.server.open_debug_page import AdminOpenDebugPage
from tests.security_checks.check_05_로그인암호안전성.conftest import (
    TOO_SHORT_9_SNIPPETS,
    assert_detail_contains,
    ensure_base_server_policy,
    run_inspection_and_get_check05,
)
from tests.security_checks.check_05_로그인암호안전성.password_controller import (
    DEFAULT_TEST_PASSWORD,
    close_windows_settings,
    ensure_default_password,
)


@pytest.mark.check05
@pytest.mark.check05_cleanup
@pytest.mark.tier_b
def test_010_종료시_기본암호_47tfhn_원복_및_서버옵션_정상인증_검증(server_session, psi_client):
    """
    종료 원복: 기본 암호(47tfhn) 및 /openDebug 4종 복구 후 정상 인증·점검 검증

    [32_0038] 테스트 종료 시 현재 테스트 계정 비밀번호를 기본 테스트 암호(47tfhn)로 원복하고,
              /openDebug 옵션 4종을 초기 상태로 복구한 뒤 기본 암호(47tfhn)로 정상 인증·점검되는지 검증
    """
    close_windows_settings()
    ensure_default_password()

    orig_opts = server_session["original_options"]
    orig_save_pw = orig_opts[
        (AdminOpenDebugPage.FLAG_SAVE_PASSWORD_CODE, AdminOpenDebugPage.FLAG_SAVE_PASSWORD_COL_IDX)
    ]
    orig_min8 = orig_opts[
        (AdminOpenDebugPage.FLAG_PW_MIN_LEN_8_CODE, AdminOpenDebugPage.FLAG_PW_MIN_LEN_8_COL_IDX)
    ]
    orig_skip_user = orig_opts[
        (AdminOpenDebugPage.FLAG_PW_SKIP_USERNAME_CODE, AdminOpenDebugPage.FLAG_PW_SKIP_USERNAME_COL_IDX)
    ]
    orig_win_act = orig_opts[
        (AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_CODE, AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_COL_IDX)
    ]

    ensure_base_server_policy(
        server_session,
        psi_client,
        save_password=orig_save_pw,
        min_len_8=orig_min8,
        skip_username=orig_skip_user,
        win_login_action=orig_win_act,
    )

    res = run_inspection_and_get_check05(psi_client, password=DEFAULT_TEST_PASSWORD, use_reinspect=False)
    assert res["status"] == "취약", (
        f"[32_0038] 기본 테스트 암호(47tfhn) 원복 후 기대='취약', 실제={res['status']!r}"
    )
    assert res["has_action_button"], "[32_0038] 원복 후 '조치' 버튼이 노출되어야 합니다."
    if not orig_min8:
        assert_detail_contains(res["detail_text"], *TOO_SHORT_9_SNIPPETS)
