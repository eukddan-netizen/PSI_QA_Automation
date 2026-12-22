"""
[그룹 2: expired_modal] 90일 초과 만료 계정에서의 Windows 로그인 암호 입력 모달 동작
(만료 팝업 / 오입력 불일치 구분 / 건너뛰기 시 5번 점검불가 vs 6번 취약 독립 판정) 테스트
- 대상 TC: 32_0006 ~ 32_0008 (check_06_로그인암호분기변경_TC.xlsx)
"""

import time
import pytest

from pages.client.modals.windows_password_modal import (
    click_windows_password_skip,
    is_windows_password_modal_open,
    submit_windows_password,
    wait_for_windows_password_modal,
)
from tests.security_checks.check_06_로그인암호분기변경.conftest import (
    CHECK05_NUM,
    CHECK_NUM,
    MSG_90_VULN_COMPACT,
    MSG_CHECK05_SKIPPED,
    assert_detail_compact_contains,
    click_start_or_reinspect_raw,
    collect_check06_result,
    ensure_base_server_policy,
    wait_for_password_modal_feedback,
)
from tests.security_checks.check_06_로그인암호분기변경.password_age_controller import (
    CHECK06_SAFE_PW_A,
    get_password_age_days,
    set_password_age,
)


@pytest.mark.check06
@pytest.mark.check06_expired_modal
@pytest.mark.tier_b
def test_010_만료계정_암호모달_만료팝업_오입력구분_및_건너뛰기_5번6번독립판정(server_session, psi_client):
    """
    만료 계정(120일) 암호 모달: 만료 안내·오입력 구분 및 건너뛰기 5번·6번 독립 판정

    [32_0006] 90일 초과(120일) 만료 계정에서 현재 암호 입력 -> '이 계정의 비밀번호가 만료되었습니다.' 팝업/안내 확인
    [32_0007] 동일 만료 상태에서 잘못된 암호 입력 -> '비밀번호가 일치하지 않습니다.' 구분 출력 확인
    [32_0008] 동일 모달에서 '건너뛰기' 클릭 -> 5번 '점검불가' vs 6번 '취약'(3개월 초과) 독립 판정 확인
    """
    ensure_base_server_policy(
        server_session,
        psi_client,
        half_year_cycle=False,
        save_password=False,
        win_login_action=False,
    )

    # 그룹 1(32_0004)에서 이어서 실행 시 120일 상태 그대로 재사용, 단독 실행 시 120일 주입
    cur_age = get_password_age_days()
    if cur_age < 95.0 or cur_age > 150.0:
        set_password_age(days=120, password=CHECK06_SAFE_PW_A)

    ctrl = psi_client["ctrl"]
    click_start_or_reinspect_raw(psi_client, use_reinspect=False)
    assert wait_for_windows_password_modal(ctrl.hwnd, timeout=15.0), (
        "[32_0006] 90일 초과 만료 상태에서 윈도우 로그인 암호 입력 모달이 노출되지 않았습니다."
    )

    # [32_0006] 현재 암호 입력 -> 만료 안내 확인
    assert submit_windows_password(ctrl.hwnd, CHECK06_SAFE_PW_A), "[32_0006] 현재 암호 제출 실패"
    expired_msg, _ = wait_for_password_modal_feedback(
        psi_client,
        keywords=("만료되었습니다", "만료"),
        timeout=8.0,
    )
    assert "만료" in expired_msg, f"[32_0006] 비밀번호 만료 안내 문구 불일치: {expired_msg!r}"
    assert wait_for_windows_password_modal(ctrl.hwnd, timeout=5.0), (
        "[32_0006] 만료 안내 후 암호 입력 모달이 재입력 대기 상태로 유지되어야 합니다."
    )

    # [32_0007] 잘못된 암호 입력 -> 오입력 불일치 안내 구분 확인
    assert submit_windows_password(ctrl.hwnd, "wrong_invalid_pw_999"), "[32_0007] 오입력 제출 실패"
    mismatch_msg, _ = wait_for_password_modal_feedback(
        psi_client,
        keywords=("일치하지 않습니다", "올바르지 않습니다"),
        timeout=8.0,
    )
    assert "만료" not in mismatch_msg, (
        f"[32_0007] 오입력 시 만료 안내가 아닌 불일치 안내가 출력되어야 합니다: {mismatch_msg!r}"
    )

    # [32_0008] 건너뛰기 -> 5번 점검불가 / 6번 취약(3개월 초과) 독립 판정 확인
    assert click_windows_password_skip(ctrl.hwnd), "[32_0008] 암호 입력 모달 '건너뛰기' 클릭 실패"

    result_page = psi_client["result_page"]
    deadline = time.time() + 30.0
    while time.time() < deadline:
        if not is_windows_password_modal_open(ctrl.hwnd) and result_page.get_active_tab_name() == "점검결과":
            st6, _ = result_page.get_item_info(item_name="로그인 암호 분기별 변경", check_num=CHECK_NUM)
            st5, _ = result_page.get_item_info(item_name="로그인 암호 안전성", check_num=CHECK05_NUM)
            if st6 == "취약" and st5 == "점검불가":
                break
        time.sleep(0.3)

    res = collect_check06_result(psi_client, include_check05_detail=True)
    assert res["check05_status"] == "점검불가", (
        f"[32_0008] 건너뛰기 후 5번 기대='점검불가', 실제={res['check05_status']!r}"
    )
    assert_detail_compact_contains(res["check05_detail_text"], MSG_CHECK05_SKIPPED)

    assert res["status"] == "취약", (
        f"[32_0008] 건너뛰기 후 6번 기대='취약'(점검불가 아님), 실제={res['status']!r}"
    )
    assert res["has_action_button"], "[32_0008] 6번 취약 시 '조치' 버튼이 노출되어야 합니다."
    assert_detail_compact_contains(res["detail_text"], MSG_90_VULN_COMPACT)
