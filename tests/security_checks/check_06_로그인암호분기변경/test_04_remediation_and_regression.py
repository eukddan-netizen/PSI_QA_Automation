"""
[그룹 4 & 5: action] 90일 기준 조치 1(제품 암호 변경 창: 현재 암호 오입력 / 동일 암호 재사용 차단 /
실제 변경·안전 전환·가점 복구 / 재점검 건너뛰기 6번 안전 유지 / flagCode:256 새 암호 재저장 회귀)
및 조치 2(Windows 로그인 옵션 열기: flagCode3:67108864 ON·변경·안전 전환·원복) 테스트
- 대상 TC: 32_0015 ~ 32_0020 (check_06_로그인암호분기변경_TC.xlsx)
"""

import time
import pytest

from pages.client.modals.password_change_modal_page import PasswordChangeModalPage
from pages.client.modals.windows_password_modal import (
    click_windows_password_skip,
    is_windows_password_modal_open,
    submit_windows_password,
    wait_for_windows_password_modal,
)
from pages.server.open_debug_page import AdminOpenDebugPage
from tests.security_checks.check_06_로그인암호분기변경.conftest import (
    CHECK05_NUM,
    CHECK_NUM,
    MSG_90_SAFE_COMPACT,
    assert_detail_compact_contains,
    calc_expected_score_delta,
    click_check06_action_button,
    click_start_or_reinspect_raw,
    collect_check06_result,
    dismiss_open_modals_if_any,
    ensure_base_server_policy,
    format_row_diffs,
    get_server_policy_score_map,
    handle_win_login_confirm_modal,
    run_inspection_and_get_check06,
    set_deploy_option_and_sync,
    wait_for_password_modal_feedback,
)
from tests.security_checks.check_06_로그인암호분기변경.password_age_controller import (
    CHECK06_SAFE_PW_A,
    CHECK06_SAFE_PW_B,
    CHECK06_SAFE_PW_C,
    close_windows_settings,
    get_password_age_days,
    set_password_age,
    set_windows_password,
    wait_for_windows_settings,
)


@pytest.mark.check06
@pytest.mark.check06_action
@pytest.mark.tier_b
def test_010_조치1_제품암호변경창_오입력_동일암호차단_실제변경_안전전환_및_건너뛰기회귀(
    server_session, psi_client
):
    """
    제품 암호 변경 창 조치: 오입력·동일암호 차단, 실제 변경 안전 전환 및 건너뛰기 회귀

    [32_0015] 90일 초과 취약 -> '조치'(제품 암호 변경 창) -> 현재 암호 오입력 시 '현재 암호가 올바르지 않습니다.' 차단
    [32_0016] 올바른 현재 암호 + 현재와 동일한 새 암호 입력 -> OS 암호 기록 정책 위반 차단 확인
    [32_0017] 올바른 현재 암호 + 다른 안전한 새 암호로 변경 완료 -> 새 암호 인증 재점검 -> 6번 '안전' 및 가점 복구
    [32_0018] 조치 직후 재점검 -> 암호 모달 오입력 차단 -> '건너뛰기' 시에도 6번이 '점검불가' 아닌 '안전' 유지 확인
    """
    ensure_base_server_policy(
        server_session,
        psi_client,
        half_year_cycle=False,
        save_password=False,
        win_login_action=False,
    )

    # 90일 초과 취약 상태 (현재 암호는 5번 안전성 충족 암호 CHECK06_SAFE_PW_A -> 32_0016 동일 암호 버튼 활성화 보장)
    set_password_age(days=120, password=CHECK06_SAFE_PW_A)
    res_vuln = run_inspection_and_get_check06(
        psi_client,
        password=CHECK06_SAFE_PW_A,
        use_reinspect=False,
        skip_modal=True,
    )
    assert res_vuln["status"] == "취약" and res_vuln["has_action_button"], (
        f"[32_0015 사전] 90일 초과 취약 상태 재현 실패: status={res_vuln['status']!r}"
    )

    score_map = get_server_policy_score_map(server_session, psi_client)
    item6_score = score_map[CHECK_NUM]

    ctrl = psi_client["ctrl"]
    pw_modal = PasswordChangeModalPage(ctrl.hwnd)
    click_check06_action_button(psi_client, expected_status="취약")
    assert pw_modal.wait_until_open(timeout=10.0), "[32_0015] 내PC보안점검 '윈도우 계정 암호 변경' 창 오픈 실패"

    try:
        # [32_0015] 현재 암호 오입력 차단
        pw_modal.fill_fields("wrong_cur_pw99", CHECK06_SAFE_PW_B)
        assert pw_modal.is_change_button_enabled(), "[32_0015] 유효 새 암호 입력 시 '변경' 버튼 활성화 필요"
        assert pw_modal.click_change()
        err_wrong = ""
        deadline = time.time() + 6.0
        while time.time() < deadline:
            err_wrong = pw_modal.get_error_message()
            if "올바르지 않습니다" in err_wrong:
                break
            time.sleep(0.2)
        assert "현재 암호가 올바르지 않습니다" in err_wrong, (
            f"[32_0015] 현재 암호 오입력 경고 문구 불일치: 실제={err_wrong!r}"
        )

        # [32_0016] 현재 암호와 동일한 새 암호 입력 -> Windows 암호 기록 정책 차단
        pw_modal.fill_fields(CHECK06_SAFE_PW_A, CHECK06_SAFE_PW_A)
        assert pw_modal.is_change_button_enabled(), (
            "[32_0016] 안전성 충족 암호를 동일 입력 시 '변경' 버튼이 활성화되어 OS 정책 검증을 타야 합니다."
        )
        assert pw_modal.click_change()
        err_same = ""
        deadline = time.time() + 6.0
        while time.time() < deadline:
            err_same = pw_modal.get_error_message()
            if err_same and "올바르지 않습니다" not in err_same:
                break
            time.sleep(0.2)
        assert pw_modal.is_open(), "[32_0016] 이전과 동일한 암호로 변경이 차단되고 모달이 유지되어야 합니다."
        assert any(kw in err_same for kw in ("정책에 위배", "암호 기록", "동일", "이전")), (
            f"[32_0016] 동일 암호 재사용 차단 안내 문구 불일치: 실제={err_same!r}"
        )
        print(f">>> [32_0016 검증 완료] 동일 암호 차단 문구: {err_same!r}")

        # [32_0017] 기존과 다른 안전한 새 암호(CHECK06_SAFE_PW_B)로 실제 변경 완료
        pw_modal.fill_fields(CHECK06_SAFE_PW_A, CHECK06_SAFE_PW_B)
        assert pw_modal.is_change_button_enabled()
        assert pw_modal.click_change()
        assert pw_modal.wait_until_closed(timeout=12.0), (
            f"[32_0017] 암호 변경 완료 후 모달 미종료 (에러={pw_modal.get_error_message()!r})"
        )
        pw_modal.dismiss_completion_alert_if_present(timeout=3.0)
    finally:
        if pw_modal.is_open():
            pw_modal.click_cancel()

    assert get_password_age_days() < 1.0, (
        "[32_0017] 조치 완료 후 Windows PasswordLastSet이 현재 시각(0일 경과)으로 갱신되어야 합니다."
    )

    # 새 암호 인증 재점검 -> 6번 안전 전환 및 가점 복구 확인
    res_safe = run_inspection_and_get_check06(
        psi_client,
        password=CHECK06_SAFE_PW_B,
        use_reinspect=True,
        skip_modal=False,
    )
    assert res_safe["status"] == "안전", f"[32_0017] 조치 후 재점검 기대='안전', 실제={res_safe['status']!r}"
    assert res_safe["has_detail_button"] and not res_safe["has_action_button"]
    assert_detail_compact_contains(res_safe["detail_text"], MSG_90_SAFE_COMPACT)

    diffs = format_row_diffs(res_vuln["rows"], res_safe["rows"])
    expected_gain = calc_expected_score_delta(res_vuln["rows"], res_safe["rows"], score_map)
    actual_gain = res_safe["stats"]["score_num"] - res_vuln["stats"]["score_num"]
    assert res_safe["stats"]["vulnerable_num"] <= res_vuln["stats"]["vulnerable_num"] - 1, (
        f"[32_0017] 상단 취약 건수 미감소: "
        f"{res_vuln['stats']['vulnerable_num']} -> {res_safe['stats']['vulnerable_num']} (변동={diffs})"
    )
    assert actual_gain == expected_gain and actual_gain >= item6_score, (
        f"[32_0017] 6번 가점 불일치: 기대={expected_gain:+d}점(6번 배점={item6_score}점), "
        f"실제={res_vuln['stats']['score_num']}->{res_safe['stats']['score_num']} ({actual_gain:+d}점, 변동={diffs})"
    )

    # [32_0018] 조치 완료 직후 재점검 -> 암호 모달 노출 -> 오입력 차단 -> '건너뛰기' 시 6번 안전 유지 회귀 검증
    click_start_or_reinspect_raw(psi_client, use_reinspect=True)
    if not wait_for_windows_password_modal(ctrl.hwnd, timeout=8.0):
        click_start_or_reinspect_raw(psi_client, use_reinspect=False)
        assert wait_for_windows_password_modal(ctrl.hwnd, timeout=12.0), (
            "[32_0018] flagCode:256 OFF 재점검 시 암호 입력 모달이 노출되어야 합니다."
        )

    assert submit_windows_password(ctrl.hwnd, "wrong_after_fix_999")
    err_after, _ = wait_for_password_modal_feedback(
        psi_client,
        keywords=("일치하지 않습니다", "올바르지 않습니다"),
        timeout=8.0,
    )
    assert err_after, "[32_0018] 오입력 안내 문구가 출력되어야 합니다."

    assert click_windows_password_skip(ctrl.hwnd), "[32_0018] '건너뛰기' 클릭 실패"
    result_page = psi_client["result_page"]
    deadline = time.time() + 25.0
    while time.time() < deadline:
        if not is_windows_password_modal_open(ctrl.hwnd) and result_page.get_active_tab_name() == "점검결과":
            st5, _ = result_page.get_item_info(item_name="로그인 암호 안전성", check_num=CHECK05_NUM)
            if st5 == "점검불가":
                break
        time.sleep(0.3)

    res_skip_after_fix = collect_check06_result(psi_client)
    assert res_skip_after_fix["status"] == "안전", (
        f"[32_0018] 조치 후 재점검 건너뛰기 시 6번이 '점검불가'로 빠지지 않고 '안전'을 유지해야 합니다. "
        f"실제={res_skip_after_fix['status']!r}"
    )
    assert_detail_compact_contains(res_skip_after_fix["detail_text"], MSG_90_SAFE_COMPACT)


@pytest.mark.check06
@pytest.mark.check06_action
@pytest.mark.tier_b
def test_020_조치1_암호저장_flagCode256_ON_조치후_새암호재저장_회귀(server_session, psi_client):
    """
    암호 저장(flagCode:256) ON 조치 후 재점검 시 새 암호 자동 재저장 회귀 및 OFF 원복

    [32_0019] /openDebug flagCode열 256행(암호 저장) ON 상태에서 6번 제품 암호 변경 창으로 암호 변경 후
              재점검 시 변경된 새 암호가 정상 재저장되어 5·6번 모두 '안전'(6번 점검불가 미발생) 회귀 검증
    """
    code = AdminOpenDebugPage.FLAG_SAVE_PASSWORD_CODE
    col = AdminOpenDebugPage.FLAG_SAVE_PASSWORD_COL_IDX

    ensure_base_server_policy(
        server_session,
        psi_client,
        half_year_cycle=False,
        save_password=False,
        win_login_action=False,
    )

    before_c, clicked_c, final_c = set_deploy_option_and_sync(
        server_session, psi_client, code, col, enabled=True, relaunch_client=True
    )
    assert before_c == "white" and clicked_c == "blue" and final_c == "yellow"

    try:
        # 1) 먼저 0일 경과(CHECK06_SAFE_PW_A)로 1차 점검하여 기존 암호가 저장되도록 설정
        set_password_age(days=0, password=CHECK06_SAFE_PW_A)
        res_init = run_inspection_and_get_check06(
            psi_client,
            password=CHECK06_SAFE_PW_A,
            use_reinspect=False,
            skip_modal=False,
        )
        assert res_init["status"] == "안전" and res_init["check05_status"] == "안전"

        # 2) 동일 암호(CHECK06_SAFE_PW_A)를 120일 경과 취약 상태로 주입 -> 점검(건너뛰기)으로 6번 취약 확보
        set_password_age(days=120, password=CHECK06_SAFE_PW_A)
        res_vuln = run_inspection_and_get_check06(
            psi_client,
            password=CHECK06_SAFE_PW_A,
            use_reinspect=True,
            skip_modal=True,
        )
        assert res_vuln["status"] == "취약" and res_vuln["has_action_button"]

        # 3) 6번 '조치'(제품 암호 변경 창)로 CHECK06_SAFE_PW_A -> CHECK06_SAFE_PW_C 변경 완료
        ctrl = psi_client["ctrl"]
        pw_modal = PasswordChangeModalPage(ctrl.hwnd)
        click_check06_action_button(psi_client, expected_status="취약")
        assert pw_modal.wait_until_open(timeout=10.0), "[32_0019] 제품 암호 변경 창 오픈 실패"
        try:
            pw_modal.fill_fields(CHECK06_SAFE_PW_A, CHECK06_SAFE_PW_C)
            assert pw_modal.is_change_button_enabled()
            assert pw_modal.click_change()
            assert pw_modal.wait_until_closed(timeout=12.0), (
                f"[32_0019] 암호 변경 후 모달 미종료 (에러={pw_modal.get_error_message()!r})"
            )
            pw_modal.dismiss_completion_alert_if_present(timeout=3.0)
        finally:
            if pw_modal.is_open():
                pw_modal.click_cancel()

        # 4) 재점검 진행 -> 변경된 새 암호(CHECK06_SAFE_PW_C)가 재저장되어 5·6번 모두 안전(6번 점검불가 미발생) 확인
        res_after = run_inspection_and_get_check06(
            psi_client,
            password=CHECK06_SAFE_PW_C,
            use_reinspect=True,
            skip_modal=False,
        )
        print(
            f">>> [32_0019 재점검 결과] modal_appeared={res_after['modal_appeared']}, "
            f"5번={res_after['check05_status']!r}, 6번={res_after['status']!r}"
        )
        assert not res_after["modal_appeared"], (
            "[32_0019 회귀 실패] flagCode:256 ON 상태에서 암호 변경 조치 후 새 암호가 저장되지 않아 "
            "재점검 시 암호 입력 모달이 다시 노출되었습니다."
        )
        assert res_after["check05_status"] == "안전", (
            f"[32_0019] 조치 후 재점검 5번 기대='안전', 실제={res_after['check05_status']!r}"
        )
        assert res_after["status"] == "안전", (
            f"[32_0019] 조치 후 재점검 6번 기대='안전'(점검불가 아님), 실제={res_after['status']!r}"
        )
        assert_detail_compact_contains(res_after["detail_text"], MSG_90_SAFE_COMPACT)
    finally:
        off_before, off_clicked, off_final = set_deploy_option_and_sync(
            server_session, psi_client, code, col, enabled=False, relaunch_client=True
        )
        if off_before != off_final:
            assert off_before == "yellow" and off_clicked == "red" and off_final == "white"


@pytest.mark.check06
@pytest.mark.check06_action
@pytest.mark.tier_b
def test_030_조치2_Windows로그인옵션열기_flagCode3_67108864_ON_안전전환_및_원복(
    server_session, psi_client
):
    """
    Windows 로그인 옵션 조치(flagCode3:67108864) ON 창 오픈, 안전 전환·가점 및 OFF 원복

    [32_0020] /openDebug flagCode3열 67108864행(조치 사용자 계정으로 변경) ON ->
              90일 초과 취약 상태에서 6번 '조치' 클릭 시 제품 창 대신 Windows '설정(로그인 옵션)' 오픈 ->
              새 안전 암호 변경 및 재점검 인증 -> 6번 '안전' 전환 및 가점 복구 -> 옵션 OFF 원복
    """
    code = AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_CODE
    col = AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_COL_IDX

    ensure_base_server_policy(
        server_session,
        psi_client,
        half_year_cycle=False,
        save_password=False,
        win_login_action=False,
    )

    before_c, clicked_c, final_c = set_deploy_option_and_sync(
        server_session, psi_client, code, col, enabled=True, relaunch_client=True
    )
    assert before_c == "white" and clicked_c == "blue" and final_c == "yellow"

    try:
        set_password_age(days=120, password=CHECK06_SAFE_PW_A)
        res_vuln = run_inspection_and_get_check06(
            psi_client,
            password=CHECK06_SAFE_PW_A,
            use_reinspect=False,
            skip_modal=True,
        )
        assert res_vuln["status"] == "취약" and res_vuln["has_action_button"]

        score_map = get_server_policy_score_map(server_session, psi_client)
        item6_score = score_map[CHECK_NUM]

        close_windows_settings()
        ctrl = psi_client["ctrl"]
        pw_modal = PasswordChangeModalPage(ctrl.hwnd)

        # 정책 동기화 지연 대응(최대 3회 재동기화 재시도)
        confirm_msg = ""
        for sync_attempt in range(1, 4):
            click_check06_action_button(psi_client, expected_status="취약")
            modal_kind, modal_info = handle_win_login_confirm_modal(psi_client, timeout=10.0)
            if modal_kind == "win_login_modal":
                confirm_msg = modal_info
                break

            print(
                f">>> [32_0020 정책 동기화 재시도 {sync_attempt}/3] "
                "flagCode3:67108864 미반영 상태(제품 창 노출) -> 4초 대기 후 재실행"
            )
            dismiss_open_modals_if_any(psi_client)
            time.sleep(4.0)
            psi_client["relaunch"]()
            ctrl = psi_client["ctrl"]
            pw_modal = PasswordChangeModalPage(ctrl.hwnd)
            res_vuln = run_inspection_and_get_check06(
                psi_client,
                password=CHECK06_SAFE_PW_A,
                use_reinspect=False,
                skip_modal=True,
            )
        else:
            pytest.fail(
                "[32_0020] flagCode3:67108864 ON 저장 후 3회 재동기화에도 "
                "Windows 로그인 옵션 안내 모달 대신 제품 암호 변경 창이 열렸습니다."
            )

        assert any(kw in confirm_msg for kw in ("로그인 옵션", "로그인 설정", "설정에서 암호를 변경")), (
            f"[32_0020] 로그인 옵션 안내 모달 문구 불일치: {confirm_msg!r}"
        )
        win_hwnd, win_summary = wait_for_windows_settings(timeout=15.0)
        assert win_hwnd, "[32_0020] Windows '설정(로그인 옵션)' 창이 열리지 않았습니다."
        assert not pw_modal.is_open(), (
            "[32_0020] flagCode3:67108864 ON 상태에서는 제품 창 대신 Windows 로그인 옵션이 열려야 합니다."
        )
        print(f">>> [32_0020 검증] Windows 로그인 옵션 창 오픈 확인: {win_summary[:100]!r}")
        close_windows_settings()

        # Windows 로그인 옵션에서 새 암호 변경 완료 시뮬레이션(현재 시각 0일) 후 새 암호 인증 재점검
        set_windows_password(CHECK06_SAFE_PW_B)
        res_safe = run_inspection_and_get_check06(
            psi_client,
            password=CHECK06_SAFE_PW_B,
            use_reinspect=True,
            skip_modal=False,
        )
        assert res_safe["status"] == "안전", (
            f"[32_0020] 새 암호 변경 후 재점검 기대='안전', 실제={res_safe['status']!r}"
        )
        assert res_safe["has_detail_button"] and not res_safe["has_action_button"]
        assert_detail_compact_contains(res_safe["detail_text"], MSG_90_SAFE_COMPACT)

        diffs = format_row_diffs(res_vuln["rows"], res_safe["rows"])
        expected_gain = calc_expected_score_delta(res_vuln["rows"], res_safe["rows"], score_map)
        actual_gain = res_safe["stats"]["score_num"] - res_vuln["stats"]["score_num"]
        assert res_safe["stats"]["vulnerable_num"] <= res_vuln["stats"]["vulnerable_num"] - 1, (
            f"[32_0020] 상단 취약 건수 미감소: "
            f"{res_vuln['stats']['vulnerable_num']} -> {res_safe['stats']['vulnerable_num']} (변동={diffs})"
        )
        assert actual_gain == expected_gain and actual_gain >= item6_score, (
            f"[32_0020] 6번 가점 불일치: 기대={expected_gain:+d}점(6번 배점={item6_score}점), "
            f"실제={res_vuln['stats']['score_num']}->{res_safe['stats']['score_num']} ({actual_gain:+d}점, 변동={diffs})"
        )
    finally:
        close_windows_settings()
        try:
            dismiss_open_modals_if_any(psi_client)
        except Exception:
            pass
        off_before, off_clicked, off_final = set_deploy_option_and_sync(
            server_session, psi_client, code, col, enabled=False, relaunch_client=True
        )
        if off_before != off_final:
            assert off_before == "yellow" and off_clicked == "red" and off_final == "white"
