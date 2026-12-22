"""
[그룹 3: 180day] 서버 /openDebug 옵션 '보안점검 패스워드 변경주기 반기로 변경' (flagCode5:8388608)
ON/OFF 제어, 동일 120일 비교(90일 취약 -> 180일 안전), 180일 경계값(정확히 180일 안전 vs 180일 초과 취약)
및 180일 정책 조치 후 안전 전환·가점 복구 테스트
- 대상 TC: 32_0009 ~ 32_0014 (check_06_로그인암호분기변경_TC.xlsx)
"""

import pytest

from pages.client.modals.password_change_modal_page import PasswordChangeModalPage
from pages.server.open_debug_page import AdminOpenDebugPage
from tests.security_checks.check_06_로그인암호분기변경.conftest import (
    CHECK_NUM,
    MSG_180_SAFE_COMPACT,
    MSG_180_VULN_COMPACT,
    MSG_90_VULN_COMPACT,
    assert_detail_compact_contains,
    calc_expected_score_delta,
    click_check06_action_button,
    ensure_base_server_policy,
    format_row_diffs,
    get_server_policy_score_map,
    run_inspection_and_get_check06,
    set_deploy_option_and_sync,
)
from tests.security_checks.check_06_로그인암호분기변경.password_age_controller import (
    CHECK06_SAFE_PW_A,
    CHECK06_SAFE_PW_B,
    get_password_age_days,
    set_password_age,
)


@pytest.mark.check06
@pytest.mark.check06_180day
@pytest.mark.tier_b
def test_010_서버옵션_반기180일_flagCode5_8388608_ON_120일비교_180일경계_조치_및_OFF원복(
    server_session, psi_client
):
    """
    반기 180일 정책(flagCode5:8388608) ON/OFF: 120일 안전·180일 경계·조치 및 가점 복구

    [32_0009] /openDebug flagCode5열 8388608행 ON (백색->파란색->노란색) 및 정책 동기화
    [32_0010] 동일 120일 경과 계정: 90일 기준 취약 -> 180일 기준 '안전' ('암호를 변경한 지 6개월이 되지 않았습니다.')
    [32_0011] 180일 기준 정확히 180일 이내 경계(179일 23시간 50분) -> '안전' (6개월 이내)
    [32_0012] 180일 기준 180일 초과 경계(180일 1시간) -> '취약' ('암호를 변경한 지 6개월이 넘었습니다.') + '조치'
    [32_0013] 180일 초과 취약 상태에서 제품 암호 변경 창 '조치' -> 새 암호 인증 재점검 -> '안전'(6개월 이내) 및 가점 복구
    [32_0014] /openDebug flagCode5열 8388608행 OFF (노란색->빨간색->백색) 원복 확인
    """
    code = AdminOpenDebugPage.FLAG_PW_CYCLE_HALF_YEAR_CODE
    col = AdminOpenDebugPage.FLAG_PW_CYCLE_HALF_YEAR_COL_IDX

    # OFF(백색) 초기 상태에서 동일 120일 경과가 90일 기준 취약임을 확보
    ensure_base_server_policy(
        server_session,
        psi_client,
        half_year_cycle=False,
        save_password=False,
        win_login_action=False,
    )
    cur_age = get_password_age_days()
    if cur_age < 115.0 or cur_age > 125.0:
        set_password_age(days=120, password=CHECK06_SAFE_PW_A)

    res_90_120d = run_inspection_and_get_check06(
        psi_client,
        password=CHECK06_SAFE_PW_A,
        use_reinspect=False,
        skip_modal=True,
    )
    assert res_90_120d["status"] == "취약", (
        f"[32_0010 사전] 90일 기준 120일 경과 기대='취약', 실제={res_90_120d['status']!r}"
    )
    assert_detail_compact_contains(res_90_120d["detail_text"], MSG_90_VULN_COMPACT)

    # [32_0009] flagCode5:8388608 ON (백->파->노)
    before_c, clicked_c, final_c = set_deploy_option_and_sync(
        server_session, psi_client, code, col, enabled=True, relaunch_client=True
    )
    assert before_c == "white", f"[32_0009] OFF 초기 기대색='white', 실제={before_c!r}"
    assert clicked_c == "blue", f"[32_0009] 클릭 직후 기대색='blue', 실제={clicked_c!r}"
    assert final_c == "yellow", f"[32_0009] 저장 후 기대색='yellow', 실제={final_c!r}"

    try:
        # [32_0010] 동일 120일 경과 -> 180일 기준 '안전' (6개월 이내)
        res_180_120d = run_inspection_and_get_check06(
            psi_client,
            password=CHECK06_SAFE_PW_A,
            use_reinspect=False,
            skip_modal=True,
        )
        assert res_180_120d["status"] == "안전", (
            f"[32_0010] 180일 기준 120일 경과 기대='안전', 실제={res_180_120d['status']!r} "
            f"(상세={res_180_120d['detail_text']!r})"
        )
        assert res_180_120d["has_detail_button"] and not res_180_120d["has_action_button"]
        assert_detail_compact_contains(res_180_120d["detail_text"], MSG_180_SAFE_COMPACT)

        # [32_0011] 정확히 180일 이내 경계 (179일 23시간 50분) -> '안전'
        set_password_age(days=179, hours=23, minutes=50, password=CHECK06_SAFE_PW_A)
        res_180_boundary = run_inspection_and_get_check06(
            psi_client,
            password=CHECK06_SAFE_PW_A,
            use_reinspect=True,
            skip_modal=True,
        )
        assert res_180_boundary["status"] == "안전", (
            f"[32_0011] 정확히 180일 경계 기대='안전', 실제={res_180_boundary['status']!r} "
            f"(상세={res_180_boundary['detail_text']!r})"
        )
        assert res_180_boundary["has_detail_button"] and not res_180_boundary["has_action_button"]
        assert_detail_compact_contains(res_180_boundary["detail_text"], MSG_180_SAFE_COMPACT)

        # [32_0012] 180일 초과 경계 (180일 1시간) -> '취약' (6개월 초과)
        set_password_age(days=180, hours=1, password=CHECK06_SAFE_PW_A)
        res_over180 = run_inspection_and_get_check06(
            psi_client,
            password=CHECK06_SAFE_PW_A,
            use_reinspect=True,
            skip_modal=True,
        )
        assert res_over180["status"] == "취약", (
            f"[32_0012] 180일 1시간 경과 기대='취약', 실제={res_over180['status']!r} "
            f"(상세={res_over180['detail_text']!r})"
        )
        assert res_over180["has_action_button"], "[32_0012] 180일 초과 취약 시 '조치' 버튼이 노출되어야 합니다."
        assert_detail_compact_contains(res_over180["detail_text"], MSG_180_VULN_COMPACT)

        # [32_0013] 180일 초과 취약 상태에서 조치(제품 암호 변경 창) -> 새 암호 인증 재점검 -> 안전 및 가점 복구
        score_map = get_server_policy_score_map(server_session, psi_client)
        item6_score = score_map[CHECK_NUM]

        ctrl = psi_client["ctrl"]
        pw_modal = PasswordChangeModalPage(ctrl.hwnd)
        click_check06_action_button(psi_client, expected_status="취약")
        assert pw_modal.wait_until_open(timeout=10.0), "[32_0013] 180일 취약 조치 시 제품 암호 변경 창 오픈 실패"
        try:
            pw_modal.fill_fields(CHECK06_SAFE_PW_A, CHECK06_SAFE_PW_B)
            assert pw_modal.is_change_button_enabled(), "[32_0013] 안전 새 암호 입력 시 '변경' 버튼 활성화 필요"
            assert pw_modal.click_change(), "[32_0013] '변경' 버튼 클릭 실패"
            assert pw_modal.wait_until_closed(timeout=12.0), (
                f"[32_0013] 암호 변경 완료 후 모달 미종료 (에러={pw_modal.get_error_message()!r})"
            )
            pw_modal.dismiss_completion_alert_if_present(timeout=3.0)
        finally:
            if pw_modal.is_open():
                pw_modal.click_cancel()

        assert get_password_age_days() < 1.0, "[32_0013] 암호 변경 후 OS PasswordLastSet이 현재 시각으로 갱신되어야 합니다."

        res_after_fix = run_inspection_and_get_check06(
            psi_client,
            password=CHECK06_SAFE_PW_B,
            use_reinspect=True,
            skip_modal=False,
        )
        assert res_after_fix["status"] == "안전", (
            f"[32_0013] 180일 정책 조치 후 기대='안전', 실제={res_after_fix['status']!r}"
        )
        assert res_after_fix["has_detail_button"] and not res_after_fix["has_action_button"]
        assert_detail_compact_contains(res_after_fix["detail_text"], MSG_180_SAFE_COMPACT)

        diffs = format_row_diffs(res_over180["rows"], res_after_fix["rows"])
        expected_gain = calc_expected_score_delta(res_over180["rows"], res_after_fix["rows"], score_map)
        actual_gain = res_after_fix["stats"]["score_num"] - res_over180["stats"]["score_num"]
        assert res_after_fix["stats"]["vulnerable_num"] <= res_over180["stats"]["vulnerable_num"] - 1, (
            f"[32_0013] 상단 취약 건수 미감소: "
            f"{res_over180['stats']['vulnerable_num']} -> {res_after_fix['stats']['vulnerable_num']} (변동={diffs})"
        )
        assert actual_gain == expected_gain and actual_gain >= item6_score, (
            f"[32_0013] 가점 불일치: 기대={expected_gain:+d}점(6번 배점={item6_score}점), "
            f"실제={res_over180['stats']['score_num']}->{res_after_fix['stats']['score_num']} "
            f"({actual_gain:+d}점, 변동={diffs})"
        )
    finally:
        # [32_0014] flagCode5:8388608 OFF (노->빨->백) 원복 검증
        off_before, off_clicked, off_final = set_deploy_option_and_sync(
            server_session, psi_client, code, col, enabled=False, relaunch_client=True
        )
        if off_before != off_final:
            assert off_before == "yellow", f"[32_0014] 해제 전 기대색='yellow', 실제={off_before!r}"
            assert off_clicked == "red", f"[32_0014] 재클릭 직후 기대색='red', 실제={off_clicked!r}"
            assert off_final == "white", f"[32_0014] 저장 후 해제 기대색='white', 실제={off_final!r}"
