"""
[그룹 1: modal] 암호 입력 모달 인증 실패 · 건너뛰기(점검불가) · 빈 암호(취약) · 암호 저장(flagCode:256) 테스트
- 대상 TC: 32_0001 ~ 32_0007 (check_05_로그인암호안전성_TC.xlsx)
"""

import time
import pytest

from pages.client.modals.windows_password_modal import (
    click_windows_password_skip,
    get_windows_password_modal_error,
    is_windows_password_modal_open,
    submit_windows_password,
    wait_for_windows_password_modal,
)
from pages.server.open_debug_page import AdminOpenDebugPage
from tests.security_checks.check_05_로그인암호안전성.conftest import (
    CHECK_NUM,
    MSG_NOT_SET,
    MSG_SKIPPED,
    STRONG_VARIANTS,
    assert_detail_contains,
    assert_detail_matches_any,
    calc_expected_score_delta,
    click_start_or_reinspect_raw,
    collect_check05_result,
    ensure_base_server_policy,
    get_server_policy_score_map,
    run_inspection_and_get_check05,
    set_deploy_option_and_sync,
)
from tests.security_checks.check_05_로그인암호안전성.password_controller import (
    DEFAULT_TEST_PASSWORD,
    SAFE_SAMPLE_PASSWORDS,
    ensure_default_password,
    set_windows_password,
)


@pytest.mark.check05
@pytest.mark.check05_modal
@pytest.mark.tier_b
def test_010_암호오입력_인증실패_및_건너뛰기_점검불가_점수감점(server_session, psi_client):
    """
    암호 오입력 인증 실패 차단, '건너뛰기' 점검불가 판정 및 서버 배점 감점 검증

    [32_0001] 암호 입력 창에서 실제 계정 암호와 다른 문자열 입력 -> 인증 실패 안내 및 재입력 대기 확인
    [32_0002] 암호 입력 창에서 '건너뛰기' 선택 -> 점검불가 + '사용자의 건너뛰기 요청으로 점검을 하지 않았습니다.' + '조치' 버튼
    [32_0007] 안전 상태 -> 건너뛰기(점검불가) 전환 시 상단 '점검불가' 건수 +1 및 서버 5번 배점 감점 확인
    """
    ensure_base_server_policy(
        server_session,
        psi_client,
        save_password=False,
        min_len_8=False,
        skip_username=False,
        win_login_action=False,
    )
    safe_pw = SAFE_SAMPLE_PASSWORDS["lower_upper_special"]
    set_windows_password(safe_pw)
    try:
        # 기준 안전 스냅샷 확보
        res_safe = run_inspection_and_get_check05(psi_client, password=safe_pw, use_reinspect=False)
        assert res_safe["status"] == "안전", f"[32_0007 사전] 기대='안전', 실제={res_safe['status']!r}"
        assert_detail_matches_any(res_safe["detail_text"], STRONG_VARIANTS)

        score_map = get_server_policy_score_map(server_session, psi_client)
        item5_score = score_map[CHECK_NUM]

        # [32_0001] 재점검 트리거 -> 암호 입력 모달 대기 -> 잘못된 암호 입력 -> 인증 실패 확인
        ctrl = psi_client["ctrl"]
        click_start_or_reinspect_raw(psi_client, use_reinspect=True)
        assert wait_for_windows_password_modal(ctrl.hwnd, timeout=15.0), (
            "[32_0001] flagCode:256 OFF 상태에서 암호 입력 모달이 노출되지 않았습니다."
        )

        assert submit_windows_password(ctrl.hwnd, "wrong_invalid_pw_999"), "[32_0001] 오입력 제출 실패"
        err_msg = ""
        deadline = time.time() + 6.0
        while time.time() < deadline:
            err_msg = get_windows_password_modal_error(ctrl.hwnd)
            if err_msg:
                break
            time.sleep(0.2)
        assert is_windows_password_modal_open(ctrl.hwnd), "[32_0001] 인증 실패 후 모달이 유지되어야 합니다."
        assert "일치하지 않습니다" in err_msg or "올바르지 않습니다" in err_msg, (
            f"[32_0001] 인증 실패 안내 문구가 기대와 다릅니다: {err_msg!r}"
        )
        print(f">>> [32_0001 검증 완료] 인증 실패 안내: {err_msg!r}")

        # [32_0002] 같은 모달에서 '건너뛰기' 클릭 -> 점검불가 확인
        assert click_windows_password_skip(ctrl.hwnd), "[32_0002] '건너뛰기' 버튼 클릭 실패"

        # 결과 탭 반영 대기
        result_page = psi_client["result_page"]
        wait_end = time.time() + 25.0
        while time.time() < wait_end:
            if not is_windows_password_modal_open(ctrl.hwnd) and result_page.get_active_tab_name() == "점검결과":
                st_now, _ = result_page.get_item_info(item_name="로그인 암호 안전성", check_num=CHECK_NUM)
                if st_now == "점검불가":
                    break
            time.sleep(0.3)

        res_skip = collect_check05_result(psi_client)
        assert res_skip["status"] == "점검불가", (
            f"[32_0002] 건너뛰기 후 기대='점검불가', 실제={res_skip['status']!r}"
        )
        assert res_skip["has_action_button"], "[32_0002] 건너뛰기(점검불가) 시 '조치' 버튼이 노출되어야 합니다."
        assert_detail_contains(res_skip["detail_text"], MSG_SKIPPED)

        # [32_0007] 안전 -> 점검불가 점수 감점 연동 확인
        expected_delta = calc_expected_score_delta(res_safe["rows"], res_skip["rows"], score_map)
        actual_delta = res_skip["stats"]["score_num"] - res_safe["stats"]["score_num"]
        assert res_skip["stats"]["cannot_check_num"] >= res_safe["stats"]["cannot_check_num"] + 1, (
            f"[32_0007] 상단 점검불가 건수가 증가하지 않았습니다: "
            f"{res_safe['stats']['cannot_check_num']} -> {res_skip['stats']['cannot_check_num']}"
        )
        assert actual_delta == expected_delta and actual_delta <= -item5_score, (
            f"[32_0007] 점검불가 감점 불일치: 기대={expected_delta:+d}점(5번 배점={item5_score}점), "
            f"실제={res_safe['stats']['score_num']}->{res_skip['stats']['score_num']} ({actual_delta:+d}점)"
        )
    finally:
        ensure_default_password()


@pytest.mark.check05
@pytest.mark.check05_modal
@pytest.mark.tier_b
def test_020_빈암호_인증_취약_건너뛰기구분(server_session, psi_client):
    """
    Windows 계정 빈 암호(미설정) 점검 시 건너뛰기와 구분된 '취약' 판정 검증

    [32_0003] Windows 계정 암호 미설정(빈 암호) 상태에서 점검 시
    건너뛰기('점검불가')와 구분되어 '취약' 및 '암호가 설정되어 있지 않습니다.' 판정 확인
    """
    ensure_base_server_policy(
        server_session,
        psi_client,
        save_password=False,
        min_len_8=False,
        skip_username=False,
        win_login_action=False,
    )
    set_windows_password("")
    try:
        res_empty = run_inspection_and_get_check05(psi_client, password="", use_reinspect=True)
        assert res_empty["status"] == "취약", (
            f"[32_0003] 빈 암호 기대='취약'(점검불가와 구분), 실제={res_empty['status']!r}"
        )
        assert res_empty["has_action_button"], "[32_0003] 빈 암호 취약 시 '조치' 버튼이 노출되어야 합니다."
        assert_detail_contains(res_empty["detail_text"], MSG_NOT_SET)
    finally:
        ensure_default_password()


@pytest.mark.check05
@pytest.mark.check05_modal
@pytest.mark.tier_b
def test_030_암호저장_flagCode256_ON_최초저장_생략_PW변경재노출_및_OFF원복(server_session, psi_client):
    """
    암호 저장(flagCode:256) ON 최초 저장·재점검 생략, PW 변경 재노출 및 OFF 원복

    [32_0004] /openDebug flagCode열 256행(암호 저장) ON(백색->파란색->노란색) ->
              최초 1차 점검 시 암호 입력 창 노출·인증·저장 -> 2차 재점검 시 입력 창 생략 확인
    [32_0005] 암호 저장 ON 상태에서 계정 비밀번호를 다른 값으로 변경 ->
              기존 저장 암호 무효화로 재점검 시 암호 입력 창 재노출 -> 새 암호 인증·재저장 후 다음 재점검 생략 확인
    [32_0006] /openDebug flagCode열 256행 OFF(노란색->빨간색->백색) 원복 -> 재점검 시 암호 입력 창 재노출 확인
    """
    code = AdminOpenDebugPage.FLAG_SAVE_PASSWORD_CODE
    col = AdminOpenDebugPage.FLAG_SAVE_PASSWORD_COL_IDX

    # 먼저 OFF(백색) 상태에서 시작해 색상 전환(백->파->노) 정밀 검증
    ensure_base_server_policy(
        server_session,
        psi_client,
        save_password=False,
        min_len_8=False,
        skip_username=False,
        win_login_action=False,
    )

    pw1 = SAFE_SAMPLE_PASSWORDS["lower_upper_special"]
    pw2 = SAFE_SAMPLE_PASSWORDS["lower_upper_digit"]
    set_windows_password(pw1)

    before_c, clicked_c, final_c = set_deploy_option_and_sync(
        server_session, psi_client, code, col, enabled=True, relaunch_client=True
    )
    assert before_c == "white", f"[32_0004] OFF 초기 기대색='white', 실제={before_c!r}"
    assert clicked_c == "blue", f"[32_0004] 클릭 직후 기대색='blue', 실제={clicked_c!r}"
    assert final_c == "yellow", f"[32_0004] 저장 후 기대색='yellow', 실제={final_c!r}"

    try:
        # [32_0004] 1차 점검: 아직 pw1이 저장되지 않았으므로 모달 노출 -> pw1 인증 및 저장
        res_first = run_inspection_and_get_check05(psi_client, password=pw1, use_reinspect=False)
        assert res_first["modal_appeared"], "[32_0004] 암호 저장 ON 최초 1차 점검 시 암호 입력 창이 노출되어야 합니다."
        assert res_first["status"] == "안전"

        # [32_0004] 2차 재점검(동일 암호): 저장된 암호가 유효하므로 모달 생략 확인
        res_second = run_inspection_and_get_check05(psi_client, password=pw1, use_reinspect=True)
        assert not res_second["modal_appeared"], (
            "[32_0004] 암호 저장 ON + 동일 암호 2차 재점검 시 암호 입력 창이 생략되어야 합니다."
        )
        assert res_second["status"] == "안전"

        # [32_0005] 비밀번호를 pw2로 변경 -> 저장 암호 무효화로 재점검 시 모달 재노출
        set_windows_password(pw2)
        res_after_change = run_inspection_and_get_check05(psi_client, password=pw2, use_reinspect=True)
        assert res_after_change["modal_appeared"], (
            "[32_0005] 암호 저장 ON 중 계정 비밀번호 변경 시 재점검에서 암호 입력 창이 다시 노출되어야 합니다."
        )
        assert res_after_change["status"] == "안전"

        # [32_0005] 새 암호(pw2) 저장 완료 후 다음 재점검에서는 다시 모달 생략 확인
        res_saved_again = run_inspection_and_get_check05(psi_client, password=pw2, use_reinspect=True)
        assert not res_saved_again["modal_appeared"], (
            "[32_0005] 변경된 새 암호 인증 저장 후 다음 재점검에서는 다시 입력 창이 생략되어야 합니다."
        )
        assert res_saved_again["status"] == "안전"
    finally:
        # [32_0006] flagCode:256 OFF(노->빨->백) 원복 검증
        off_before, off_clicked, off_final = set_deploy_option_and_sync(
            server_session, psi_client, code, col, enabled=False, relaunch_client=True
        )
        assert off_before == "yellow", f"[32_0006] 해제 전 기대색='yellow', 실제={off_before!r}"
        assert off_clicked == "red", f"[32_0006] 재클릭 직후 기대색='red', 실제={off_clicked!r}"
        assert off_final == "white", f"[32_0006] 저장 후 해제 기대색='white', 실제={off_final!r}"

        ensure_default_password()
        res_off = run_inspection_and_get_check05(psi_client, password=DEFAULT_TEST_PASSWORD, use_reinspect=False)
        assert res_off["modal_appeared"], "[32_0006] 암호 저장 OFF 원복 후 점검 시 암호 입력 창이 노출되어야 합니다."
