"""
[그룹 6: action] 조치 3종(암호 점검 다시 시작 / 제품 암호 변경 창 / Windows 로그인 옵션 열기)
및 제품 암호 변경 창 입력 유효성 차단 테스트
- 대상 TC: 32_0029 ~ 32_0037 (check_05_로그인암호안전성_TC.xlsx)
"""

import time
import pytest

from pages.client.modals.password_change_modal_page import PasswordChangeModalPage
from pages.client.modals.windows_password_modal import (
    is_windows_password_modal_open,
    submit_windows_password,
    wait_for_windows_password_modal,
)
from pages.server.open_debug_page import AdminOpenDebugPage
from tests.security_checks.check_05_로그인암호안전성.conftest import (
    CHECK_NUM,
    CONTAINS_USERNAME_VARIANTS,
    MSG_SKIPPED,
    STRONG_VARIANTS,
    assert_detail_contains,
    assert_detail_matches_any,
    calc_expected_score_delta,
    click_check05_action_button,
    collect_check05_result,
    dismiss_open_modals_if_any,
    ensure_base_server_policy,
    get_server_policy_score_map,
    handle_win_login_confirm_modal,
    reset_to_vulnerable_default_and_inspect,
    run_inspection_and_get_check05,
    set_deploy_option_and_sync,
)
from tests.security_checks.check_05_로그인암호안전성.password_controller import (
    DEFAULT_TEST_PASSWORD,
    SAFE_SAMPLE_PASSWORDS,
    close_windows_settings,
    ensure_default_password,
    get_current_username,
    set_windows_password,
    wait_for_windows_settings,
)


@pytest.mark.check05
@pytest.mark.check05_action
@pytest.mark.tier_b
def test_010_조치1_건너뛰기후_암호점검다시시작_안전전환_및_점수복구(server_session, psi_client):
    """
    건너뛰기('점검불가') 조치 -> 암호 점검 다시 시작 인증 후 안전 전환 및 가점 복구

    [32_0029] 건너뛰기('점검불가') 상태에서 5번 '조치' 버튼 클릭 ->
              암호 입력 창 재오픈('암호 점검 다시 시작') -> 현재 안전 암호 인증 ->
              '안전' 전환, 점검불가 건수 -1 및 서버 5번 배점 가점 복구 검증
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
        # 1) 건너뛰기로 점검불가 상태 생성
        res_skip = run_inspection_and_get_check05(
            psi_client,
            password=safe_pw,
            use_reinspect=False,
            skip_modal=True,
        )
        assert res_skip["status"] == "점검불가" and res_skip["has_action_button"]
        assert_detail_contains(res_skip["detail_text"], MSG_SKIPPED)

        score_map = get_server_policy_score_map(server_session, psi_client)
        item5_score = score_map[CHECK_NUM]

        # 2) '조치' 클릭 -> 암호 입력 창이 다시 열려야 함
        ctrl = psi_client["ctrl"]
        click_check05_action_button(psi_client, expected_status="점검불가")
        assert wait_for_windows_password_modal(ctrl.hwnd, timeout=12.0), (
            "[32_0029] 건너뛰기 후 '조치' 클릭 시 암호 입력 창이 다시 열리지 않았습니다."
        )

        # 3) 현재 안전 암호 인증 -> 안전 전환 및 점수 복구 대기
        psi_client["result_page"].bring_to_front()
        time.sleep(0.3)
        assert submit_windows_password(ctrl.hwnd, safe_pw), "[32_0029] 재오픈 모달 암호 인증 실패"
        time.sleep(1.5)
        if is_windows_password_modal_open(ctrl.hwnd):
            print(">>> [32_0029] 모달 잔존 감지 -> 1회 재입력 시도")
            submit_windows_password(ctrl.hwnd, safe_pw)

        result_page = psi_client["result_page"]
        deadline = time.time() + 25.0
        while time.time() < deadline:
            if not is_windows_password_modal_open(ctrl.hwnd) and result_page.get_active_tab_name() == "점검결과":
                st_now, _ = result_page.get_item_info(item_name="로그인 암호 안전성", check_num=CHECK_NUM)
                if st_now == "안전":
                    break
            time.sleep(0.3)

        res_safe = collect_check05_result(psi_client)
        assert res_safe["status"] == "안전", (
            f"[32_0029] 암호 점검 다시 시작 인증 후 기대='안전', 실제={res_safe['status']!r}"
        )
        assert res_safe["has_detail_button"] and not res_safe["has_action_button"]
        assert_detail_matches_any(res_safe["detail_text"], STRONG_VARIANTS)

        expected_gain = calc_expected_score_delta(res_skip["rows"], res_safe["rows"], score_map)
        actual_gain = res_safe["stats"]["score_num"] - res_skip["stats"]["score_num"]
        assert res_safe["stats"]["cannot_check_num"] <= res_skip["stats"]["cannot_check_num"] - 1, (
            f"[32_0029] 상단 점검불가 건수 미감소: "
            f"{res_skip['stats']['cannot_check_num']} -> {res_safe['stats']['cannot_check_num']}"
        )
        assert actual_gain == expected_gain and actual_gain >= item5_score, (
            f"[32_0029] 점검불가->안전 가점 불일치: 기대={expected_gain:+d}점(5번 배점={item5_score}점), "
            f"실제={res_skip['stats']['score_num']}->{res_safe['stats']['score_num']} ({actual_gain:+d}점)"
        )
    finally:
        ensure_default_password()


@pytest.mark.check05
@pytest.mark.check05_action
@pytest.mark.tier_b
def test_020_조치2_제품암호변경창_유효성차단_현재암호오입력_한글_길이_조합_사용자명(server_session, psi_client):
    """
    제품 암호 변경 창 유효성 차단(현재 암호 오입력·9자 미만·조합 부족·한글·사용자명) 검증

    [32_0030] 제품 암호 변경 창 오픈 및 현재 암호 오입력 시 '현재 암호가 올바르지 않습니다.' 차단
    [32_0031] 9자 미만(3종 8자 / 2종 8자 / 1종 8자) 변경 불가(버튼 비활성화) 검증
    [32_0032] 9자 이상 2가지 조합 6종 모두 변경 불가 검증
    [32_0033] 9자 이상 1가지 조합 4종 모두 변경 불가 검증
    [32_0034] 비허용 문자(한글) 입력 시 '입력할 수 없는 문자가 포함되어 있습니다.' 및 변경 불가 검증
    [32_0035] 사용자명 포함 9자 이상 3종 입력 시 조치 창 또는 재점검 정책 연동 확인
    """
    ensure_base_server_policy(
        server_session,
        psi_client,
        save_password=False,
        min_len_8=False,
        skip_username=False,
        win_login_action=False,
    )

    reset_to_vulnerable_default_and_inspect(psi_client, use_reinspect=True)
    ctrl = psi_client["ctrl"]
    pw_modal = PasswordChangeModalPage(ctrl.hwnd)

    click_check05_action_button(psi_client, expected_status="취약")
    assert pw_modal.wait_until_open(timeout=10.0), "[32_0030] 내PC보안점검 '윈도우 계정 암호 변경' 창이 열리지 않았습니다."

    try:
        # [32_0031] 9자 미만 (3종/2종/1종) -> '변경' 버튼 비활성화 확인
        pw_modal.fill_fields(DEFAULT_TEST_PASSWORD, "Qwe12312")
        for label, short_pw in (
            ("3종 8자", "Qwe12312"),
            ("2종 8자", "QWEqweqw"),
            ("1종 8자", "12312312"),
        ):
            pw_modal.set_new_password_only(short_pw)
            assert not pw_modal.is_change_button_enabled(), (
                f"[32_0031] {label}({short_pw}) 입력 시 '변경' 버튼이 비활성화되어야 합니다."
            )

        # [32_0032] 9자 이상 2가지 조합 6종 -> 모두 '변경' 버튼 비활성화 확인
        for label, two_cat_pw in (
            ("소+대", "Qweqweqwe"),
            ("소+특", "qweqwe!@#"),
            ("소+숫", "qweqwe123"),
            ("대+특", "QWEQWE!@#"),
            ("대+숫", "QWEQWE123"),
            ("특+숫", "!@#!@#123"),
        ):
            pw_modal.set_new_password_only(two_cat_pw)
            assert not pw_modal.is_change_button_enabled(), (
                f"[32_0032] 2종({label}) 입력 시 '변경' 버튼이 비활성화되어야 합니다."
            )

        # [32_0033] 9자 이상 1가지 조합 4종 -> 모두 '변경' 버튼 비활성화 확인
        for label, one_cat_pw in (
            ("소문자", "qweqweqwe"),
            ("대문자", "QWEQWEQWE"),
            ("특수문자", "!@#!@#!@#"),
            ("숫자", "123123123"),
        ):
            pw_modal.set_new_password_only(one_cat_pw)
            assert not pw_modal.is_change_button_enabled(), (
                f"[32_0033] 1종({label}) 입력 시 '변경' 버튼이 비활성화되어야 합니다."
            )

        # [32_0034] 한글 입력 -> '입력할 수 없는 문자가 포함되어 있습니다.' + 변경 불가
        pw_modal.set_new_password_only("한글123!@#A")
        assert not pw_modal.is_change_button_enabled(), "[32_0034] 한글 포함 시 '변경' 버튼이 비활성화되어야 합니다."
        kor_err = pw_modal.get_error_message()
        assert "입력할 수 없는 문자" in kor_err, (
            f"[32_0034] 한글 입력 경고 문구 누락: 실제={kor_err!r}"
        )

        # [32_0030] 현재 암호 오입력 + 유효한 새 암호 -> '변경' 클릭 시 '현재 암호가 올바르지 않습니다.'
        pw_modal.fill_fields("wrong_cur_pw99", SAFE_SAMPLE_PASSWORDS["lower_upper_special"])
        assert pw_modal.is_change_button_enabled(), "[32_0030] 유효한 새 암호 입력 시 '변경' 버튼이 활성화되어야 합니다."
        assert pw_modal.click_change()
        err_msg = ""
        deadline = time.time() + 6.0
        while time.time() < deadline:
            err_msg = pw_modal.get_error_message()
            if "올바르지 않습니다" in err_msg:
                break
            time.sleep(0.2)
        assert "현재 암호가 올바르지 않습니다" in err_msg, (
            f"[32_0030] 현재 암호 오입력 경고 문구 불일치: 실제={err_msg!r}"
        )

        # [32_0035] 사용자명 포함 암호 입력 시 동작 확인 (모달 차단 또는 변경 후 재점검 취약)
        username = get_current_username()
        user_pw = f"{username}QWE!1a" if len(username) < 5 else f"{username}QWE!1"
        pw_modal.fill_fields(DEFAULT_TEST_PASSWORD, user_pw)
        if not pw_modal.is_change_button_enabled():
            print(f">>> [32_0035 확인] 제품 암호 변경 창에서 사용자명 포함 암호 변경 차단됨 (버튼 비활성화)")
            pw_modal.click_cancel()
        else:
            pw_modal.click_change()
            time.sleep(1.0)
            if pw_modal.is_open():
                err_u = pw_modal.get_error_message()
                print(f">>> [32_0035 확인] 제품 암호 변경 창에서 사용자명 포함 차단 문구: {err_u!r}")
                pw_modal.click_cancel()
            else:
                pw_modal.dismiss_completion_alert_if_present(timeout=3.0)
                res_u = run_inspection_and_get_check05(psi_client, password=user_pw, use_reinspect=True)
                assert res_u["status"] == "취약", (
                    f"[32_0035] 사용자명 포함 변경 허용 후 재점검 기대='취약', 실제={res_u['status']!r}"
                )
                assert_detail_matches_any(res_u["detail_text"], CONTAINS_USERNAME_VARIANTS)
    finally:
        if pw_modal.is_open():
            pw_modal.click_cancel()
        ensure_default_password()


@pytest.mark.check05
@pytest.mark.check05_action
@pytest.mark.tier_b
def test_030_조치2_제품암호변경창_실제안전암호변경_안전전환_및_점수복구(server_session, psi_client):
    """
    취약(47tfhn) 조치 -> 제품 암호 변경 창 안전 암호 변경, 안전 전환 및 가점 복구

    [32_0036] 취약(47tfhn) 상태에서 '조치' -> 제품 암호 변경 창에서 실제 안전 암호로 변경 완료 ->
              새 암호로 재점검 인증 -> '안전' 전환, 취약 건수 -1 및 서버 5번 배점 가점 복구 검증
    """
    ensure_base_server_policy(
        server_session,
        psi_client,
        save_password=False,
        min_len_8=False,
        skip_username=False,
        win_login_action=False,
    )

    res_vuln = reset_to_vulnerable_default_and_inspect(psi_client, use_reinspect=True)
    score_map = get_server_policy_score_map(server_session, psi_client)
    item5_score = score_map[CHECK_NUM]

    new_safe_pw = SAFE_SAMPLE_PASSWORDS["lower_upper_special"]
    ctrl = psi_client["ctrl"]
    pw_modal = PasswordChangeModalPage(ctrl.hwnd)

    try:
        click_check05_action_button(psi_client, expected_status="취약")
        assert pw_modal.wait_until_open(timeout=10.0), "[32_0036] 제품 암호 변경 창 오픈 실패"

        pw_modal.fill_fields(DEFAULT_TEST_PASSWORD, new_safe_pw)
        assert pw_modal.is_change_button_enabled(), "[32_0036] 안전 새 암호 입력 시 '변경' 버튼이 활성화되어야 합니다."
        assert pw_modal.click_change(), "[32_0036] '변경' 버튼 클릭 실패"

        assert pw_modal.wait_until_closed(timeout=12.0), (
            f"[32_0036] 암호 변경 완료 후 모달이 닫히지 않았습니다 (에러={pw_modal.get_error_message()!r})"
        )
        pw_modal.dismiss_completion_alert_if_present(timeout=3.0)

        # 변경된 새 암호로 재점검 인증 -> 안전 전환 및 가점 확인
        res_safe = run_inspection_and_get_check05(psi_client, password=new_safe_pw, use_reinspect=True)
        print(
            f">>> [32_0036 재점검1] modal_appeared={res_safe.get('modal_appeared')}, "
            f"inspection_ran={res_safe.get('inspection_ran')}"
        )
        if not res_safe.get("inspection_ran"):
            print(
                ">>> [32_0036] 재점검 버튼 클릭 후 실제 점검 미실행 감지 -> "
                "메인 탭에서 '▶ 점검 시작'으로 1회 재시도"
            )
            res_safe = run_inspection_and_get_check05(psi_client, password=new_safe_pw, use_reinspect=False)
            print(
                f">>> [32_0036 재점검2] modal_appeared={res_safe.get('modal_appeared')}, "
                f"inspection_ran={res_safe.get('inspection_ran')}"
            )

        assert res_safe["status"] == "안전", (
            f"[32_0036] 실제 암호 변경 후 재점검 기대='안전', 실제={res_safe['status']!r}"
        )
        assert res_safe["has_detail_button"] and not res_safe["has_action_button"]
        assert_detail_matches_any(res_safe["detail_text"], STRONG_VARIANTS)

        before_map = {int(r["no"]): r["status"] for r in res_vuln["rows"]}
        after_map = {int(r["no"]): r["status"] for r in res_safe["rows"]}
        changed_rows = [
            f"#{no}: {before_map.get(no)}->{after_st}"
            for no, after_st in sorted(after_map.items())
            if before_map.get(no) != after_st
        ]
        print(f">>> [32_0036 항목 변동] {changed_rows}")

        expected_gain = calc_expected_score_delta(res_vuln["rows"], res_safe["rows"], score_map)
        actual_gain = res_safe["stats"]["score_num"] - res_vuln["stats"]["score_num"]
        assert res_safe["stats"]["vulnerable_num"] <= res_vuln["stats"]["vulnerable_num"] - 1, (
            f"[32_0036] 상단 취약 건수 미감소: "
            f"{res_vuln['stats']['vulnerable_num']} -> {res_safe['stats']['vulnerable_num']} "
            f"(항목 변동={changed_rows})"
        )
        assert actual_gain == expected_gain and actual_gain >= item5_score, (
            f"[32_0036] 취약->안전 가점 불일치: 기대={expected_gain:+d}점(5번 배점={item5_score}점), "
            f"실제={res_vuln['stats']['score_num']}->{res_safe['stats']['score_num']} ({actual_gain:+d}점, "
            f"항목 변동={changed_rows})"
        )
    finally:
        if pw_modal.is_open():
            pw_modal.click_cancel()
        ensure_default_password()


@pytest.mark.check05
@pytest.mark.check05_action
@pytest.mark.tier_b
def test_040_조치3_Windows로그인옵션열기_flagCode3_67108864_ON_안전전환_및_원복(server_session, psi_client):
    """
    Windows 로그인 옵션 조치(flagCode3:67108864) ON 창 오픈, 안전 전환·가점 및 OFF 원복

    [32_0037] 32_0036 안전 전환 후 47tfhn 재변경·재점검으로 취약 상태('조치' 버튼) 재현 ->
              /openDebug flagCode3열 67108864행(조치 사용자 계정으로 변경) ON ->
              5번 '조치' 클릭 시 제품 창 대신 Windows '설정(로그인 옵션)' 창 오픈 확인 ->
              새 안전 암호 변경 후 재점검 안전 전환 및 가점 복구 -> 옵션 OFF 원복
    """
    code = AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_CODE
    col = AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_COL_IDX

    ensure_base_server_policy(
        server_session,
        psi_client,
        save_password=False,
        min_len_8=False,
        skip_username=False,
        win_login_action=False,
    )

    before_c, clicked_c, final_c = set_deploy_option_and_sync(
        server_session, psi_client, code, col, enabled=True, relaunch_client=True
    )
    assert before_c == "white", f"[32_0037] flagCode3:67108864 OFF 초기 기대색='white', 실제={before_c!r}"
    assert clicked_c == "blue", f"[32_0037] 클릭 직후 기대색='blue', 실제={clicked_c!r}"
    assert final_c == "yellow", f"[32_0037] 저장 후 기대색='yellow', 실제={final_c!r}"

    try:
        # 47tfhn 취약 상태 재현
        res_vuln = reset_to_vulnerable_default_and_inspect(psi_client, use_reinspect=False)
        score_map = get_server_policy_score_map(server_session, psi_client)
        item5_score = score_map[CHECK_NUM]

        close_windows_settings()
        ctrl = psi_client["ctrl"]
        pw_modal = PasswordChangeModalPage(ctrl.hwnd)

        # '조치' 클릭 -> 안내 모달('설정 > 계정 > 로그인 옵션 창이 열립니다') 확인 클릭 -> Windows 설정 창 오픈 검증
        # (서버 /openDebug flagCode3:67108864 반영이 지연되어 제품 암호 변경 창이 먼저 열린 경우 재동기화 재시도)
        confirm_msg = ""
        for sync_attempt in range(1, 4):
            click_check05_action_button(psi_client, expected_status="취약")
            modal_kind, modal_info = handle_win_login_confirm_modal(psi_client, timeout=10.0)
            if modal_kind == "win_login_modal":
                confirm_msg = modal_info
                break

            print(
                f">>> [32_0037 정책 동기화 재시도 {sync_attempt}/3] "
                "flagCode3:67108864 미반영 상태(제품 암호 변경 창 노출) -> 모달 닫기 후 4초 대기 및 재실행"
            )
            dismiss_open_modals_if_any(psi_client)
            time.sleep(4.0)
            psi_client["relaunch"]()
            ctrl = psi_client["ctrl"]
            pw_modal = PasswordChangeModalPage(ctrl.hwnd)
            res_vuln = reset_to_vulnerable_default_and_inspect(psi_client, use_reinspect=False)
        else:
            pytest.fail(
                "[32_0037] flagCode3:67108864 ON 저장 후 3회 재동기화에도 "
                "Windows 로그인 옵션 안내 모달 대신 제품 암호 변경 창이 열렸습니다."
            )

        assert any(kw in confirm_msg for kw in ("로그인 옵션", "로그인 설정", "설정에서 암호를 변경")), (
            f"[32_0037] 로그인 옵션 안내 모달 문구 불일치: {confirm_msg!r}"
        )
        win_hwnd, win_summary = wait_for_windows_settings(timeout=15.0)
        assert win_hwnd, "[32_0037] Windows '설정(로그인 옵션)' 창이 열리지 않았습니다."
        assert not pw_modal.is_open(), (
            "[32_0037] flagCode3:67108864 ON 상태에서는 제품 암호 변경 창 대신 Windows 로그인 옵션이 열려야 합니다."
        )
        print(f">>> [32_0037 검증] Windows 로그인 옵션 창 오픈 확인: {win_summary[:100]!r}")
        close_windows_settings()

        # Windows 로그인 옵션에서 안전 암호로 변경 완료 후 재점검 검증
        new_safe_pw = SAFE_SAMPLE_PASSWORDS["upper_special_digit"]
        set_windows_password(new_safe_pw)
        res_safe = run_inspection_and_get_check05(psi_client, password=new_safe_pw, use_reinspect=True)
        assert res_safe["status"] == "안전", (
            f"[32_0037] 새 암호 변경 후 재점검 기대='안전', 실제={res_safe['status']!r}"
        )
        assert res_safe["has_detail_button"] and not res_safe["has_action_button"]
        assert_detail_matches_any(res_safe["detail_text"], STRONG_VARIANTS)

        expected_gain = calc_expected_score_delta(res_vuln["rows"], res_safe["rows"], score_map)
        actual_gain = res_safe["stats"]["score_num"] - res_vuln["stats"]["score_num"]
        assert res_safe["stats"]["vulnerable_num"] <= res_vuln["stats"]["vulnerable_num"] - 1
        assert actual_gain == expected_gain and actual_gain >= item5_score, (
            f"[32_0037] 가점 불일치: 기대={expected_gain:+d}점(5번 배점={item5_score}점), "
            f"실제={res_vuln['stats']['score_num']}->{res_safe['stats']['score_num']} ({actual_gain:+d}점)"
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
            assert off_before == "yellow"
            assert off_clicked == "red"
            assert off_final == "white"
        ensure_default_password()
