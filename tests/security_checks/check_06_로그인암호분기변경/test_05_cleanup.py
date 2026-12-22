"""
[그룹 7: cleanup] 6번 점검 종료 후 Windows 시각·시간 동기화, 기본 암호(47tfhn, 0일 경과)
및 /openDebug 옵션 3종 원복 검증
- 대상 TC: 32_0024 (check_06_로그인암호분기변경_TC.xlsx)
"""

import pytest

from pages.server.open_debug_page import AdminOpenDebugPage
from tests.security_checks.check_06_로그인암호분기변경.conftest import (
    MSG_90_SAFE_COMPACT,
    assert_detail_compact_contains,
    ensure_base_server_policy,
    run_inspection_and_get_check06,
)
from tests.security_checks.check_06_로그인암호분기변경.password_age_controller import (
    DEFAULT_TEST_PASSWORD,
    close_windows_settings,
    get_password_age_days,
    reset_password_and_age_to_default,
)


@pytest.mark.check06
@pytest.mark.check06_cleanup
@pytest.mark.tier_b
def test_010_종료원복_시각_기본암호47tfhn_및_서버옵션_복구검증(server_session, psi_client):
    """
    종료 원복: 시간 동기화·기본 암호(47tfhn, 0일)·/openDebug 3종 OFF 및 6번 안전 검증

    [32_0024]
    1) 열려 있는 Windows 설정 창 정리 및 시간 동기화·기본 테스트 암호(47tfhn, 0일 경과) 원복
    2) /openDebug 옵션 3종(flagCode5:8388608, flagCode:256, flagCode3:67108864) OFF(백색) 원복 확인
    3) 클라이언트 점검 시 기본 암호(47tfhn) 정상 인증 및 6번 항목 '안전'(3개월 이내) 확인
    """
    close_windows_settings()
    reset_password_and_age_to_default()
    ensure_base_server_policy(
        server_session,
        psi_client,
        half_year_cycle=False,
        save_password=False,
        win_login_action=False,
    )

    open_debug_page: AdminOpenDebugPage = server_session["open_debug_page"]
    for code, col, label in (
        (AdminOpenDebugPage.FLAG_PW_CYCLE_HALF_YEAR_CODE, AdminOpenDebugPage.FLAG_PW_CYCLE_HALF_YEAR_COL_IDX, "flagCode5:8388608"),
        (AdminOpenDebugPage.FLAG_SAVE_PASSWORD_CODE, AdminOpenDebugPage.FLAG_SAVE_PASSWORD_COL_IDX, "flagCode:256"),
        (AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_CODE, AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_COL_IDX, "flagCode3:67108864"),
    ):
        state = open_debug_page.get_deploy_option_state(code, col)
        assert state["color"] == "white", (
            f"[32_0024] {label} OFF(백색) 원복 실패: 현재={state['color']!r}"
        )

    age_days = get_password_age_days()
    assert age_days < 1.0, f"[32_0024] PasswordLastSet 현재 시각 초기화 실패: 경과={age_days:.4f}일"

    res = run_inspection_and_get_check06(
        psi_client,
        password=DEFAULT_TEST_PASSWORD,
        use_reinspect=False,
        skip_modal=False,
    )
    assert res["status"] == "안전", f"[32_0024] 기본 암호 원복 후 6번 기대='안전', 실제={res['status']!r}"
    assert res["has_detail_button"] and not res["has_action_button"]
    assert_detail_compact_contains(res["detail_text"], MSG_90_SAFE_COMPACT)
