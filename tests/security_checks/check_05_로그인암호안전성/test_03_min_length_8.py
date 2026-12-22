"""
[그룹 4: len8] 서버 옵션 - 최소 길이 8자 정책 (/openDebug flagCode6열 1행 ON/OFF) 테스트
- 대상 TC: 32_0018 ~ 32_0022 (check_05_로그인암호안전성_TC.xlsx)
"""

import pytest

from pages.client.modals.password_change_modal_page import PasswordChangeModalPage
from pages.server.open_debug_page import AdminOpenDebugPage
from tests.security_checks.check_05_로그인암호안전성.conftest import (
    CHECK_NUM,
    INSUFFICIENT_8_SNIPPETS,
    STRONG_VARIANTS,
    TOO_SHORT_8_SNIPPETS,
    TOO_SHORT_9_SNIPPETS,
    assert_detail_contains,
    assert_detail_matches_any,
    calc_expected_score_delta,
    click_check05_action_button,
    ensure_base_server_policy,
    get_server_policy_score_map,
    run_inspection_and_get_check05,
    set_deploy_option_and_sync,
)
from tests.security_checks.check_05_로그인암호안전성.password_controller import (
    ensure_default_password,
    set_windows_password,
)


@pytest.mark.check05
@pytest.mark.check05_len8
@pytest.mark.tier_b
def test_010_최소8자정책_flagCode6_1_ON_8자안전_7자취약_8자2종취약_및_OFF원복(server_session, psi_client):
    """
    최소 8자 정책(flagCode6:1) ON/OFF: 8자 3종 안전 vs 7자 3종·8자 2종 취약 비교

    [32_0018] /openDebug flagCode6열 1행(보안점검 패스워드 제한 8자리 변경) ON(백색->파란색->노란색) + 정책 동기화
    [32_0019] 8자 3종 암호(Qwe123!@): 최소 9자 정책에서는 취약, 최소 8자 정책에서는 안전 비교 확인
    [32_0020] 7자 3종 암호(Qwe12!@): 최소 8자 정책에서 1자 부족 취약 + '8자 이상' 문구 확인
    [32_0021] 8자 2종 암호(Qweqweqw): 최소 8자 정책에서 문자 조합 부족 취약 + '8자 이상' 문구 확인
    [32_0022] /openDebug flagCode6열 1행 OFF(노란색->빨간색->백색) 원복 + 8자 암호 다시 취약 복구 확인
    """
    code = AdminOpenDebugPage.FLAG_PW_MIN_LEN_8_CODE
    col = AdminOpenDebugPage.FLAG_PW_MIN_LEN_8_COL_IDX

    ensure_base_server_policy(
        server_session,
        psi_client,
        save_password=False,
        min_len_8=False,
        skip_username=False,
        win_login_action=False,
    )

    pw_8_3cat = "Qwe123!@"
    pw_7_3cat = "Qwe12!@"
    pw_8_2cat = "Qweqweqw"

    # [32_0018] flagCode6열 1행 ON (백->파->노)
    before_c, clicked_c, final_c = set_deploy_option_and_sync(
        server_session, psi_client, code, col, enabled=True, relaunch_client=True
    )
    assert before_c == "white", f"[32_0018] OFF 초기 기대색='white', 실제={before_c!r}"
    assert clicked_c == "blue", f"[32_0018] 클릭 직후 기대색='blue', 실제={clicked_c!r}"
    assert final_c == "yellow", f"[32_0018] 저장 후 기대색='yellow', 실제={final_c!r}"

    try:
        # [32_0019] 8자 3종 -> 최소 8자 정책에서 '안전'
        set_windows_password(pw_8_3cat)
        res_8_safe = run_inspection_and_get_check05(psi_client, password=pw_8_3cat, use_reinspect=False)
        assert res_8_safe["status"] == "안전", (
            f"[32_0019] 최소 8자 정책 + 8자 3종 기대='안전', 실제={res_8_safe['status']!r}"
        )
        assert res_8_safe["has_detail_button"] and not res_8_safe["has_action_button"]
        assert_detail_matches_any(res_8_safe["detail_text"], STRONG_VARIANTS)

        # [32_0020] 7자 3종 -> 최소 8자 정책에서 1자 부족 취약 ('8자 이상')
        set_windows_password(pw_7_3cat)
        res_7_short = run_inspection_and_get_check05(psi_client, password=pw_7_3cat, use_reinspect=True)
        assert res_7_short["status"] == "취약", (
            f"[32_0020] 최소 8자 정책 + 7자 3종 기대='취약', 실제={res_7_short['status']!r}"
        )
        assert res_7_short["has_action_button"]
        assert_detail_contains(res_7_short["detail_text"], *TOO_SHORT_8_SNIPPETS)

        # [32_0021] 8자 2종 -> 길이 통과 후 문자 조합 부족 취약 ('8자 이상')
        set_windows_password(pw_8_2cat)
        res_8_2cat = run_inspection_and_get_check05(psi_client, password=pw_8_2cat, use_reinspect=True)
        assert res_8_2cat["status"] == "취약", (
            f"[32_0021] 최소 8자 정책 + 8자 2종 기대='취약', 실제={res_8_2cat['status']!r}"
        )
        assert res_8_2cat["has_action_button"]
        assert_detail_contains(res_8_2cat["detail_text"], *INSUFFICIENT_8_SNIPPETS)
    finally:
        # [32_0022] flagCode6열 1행 OFF 원복 (노->빨->백)
        off_before, off_clicked, off_final = set_deploy_option_and_sync(
            server_session, psi_client, code, col, enabled=False, relaunch_client=True
        )
        assert off_before == "yellow", f"[32_0022] 해제 전 기대색='yellow', 실제={off_before!r}"
        assert off_clicked == "red", f"[32_0022] 재클릭 직후 기대색='red', 실제={off_clicked!r}"
        assert off_final == "white", f"[32_0022] 저장 후 해제 기대색='white', 실제={off_final!r}"

        # 원복 후 8자 3종 암호가 다시 9자 정책 기준 취약으로 복구되는지 확인
        try:
            set_windows_password(pw_8_3cat)
            res_reverted = run_inspection_and_get_check05(psi_client, password=pw_8_3cat, use_reinspect=False)
            assert res_reverted["status"] == "취약", (
                f"[32_0022] 9자 정책 복구 후 8자 암호 기대='취약', 실제={res_reverted['status']!r}"
            )
            assert_detail_contains(res_reverted["detail_text"], *TOO_SHORT_9_SNIPPETS)
        finally:
            ensure_default_password()


@pytest.mark.check05
@pytest.mark.check05_len8
@pytest.mark.check05_action
@pytest.mark.tier_b
def test_020_최소8자정책_7자취약_조치창_8자변경_안전전환(server_session, psi_client):
    """
    최소 8자 정책 ON + 7자 취약 -> 제품 암호 변경 창 차단·8자 변경·안전 전환 및 원복

    [32_0020_조치] /openDebug flagCode6열 1행(최소 8자 정책) ON + 7자 취약 상태에서
                   '조치'(제품 암호 변경 창) 실행 ->
                   1) 7자 3종 및 8자 2종 입력 시 '변경' 버튼 비활성화(차단) 확인
                   2) 8자 3종 입력 시 '변경' 버튼 활성화 및 실제 암호 변경 완료 확인
                   3) 변경된 8자 암호로 재점검 -> '안전' 전환, 취약 건수 -1 및 서버 5번 배점 가점 복구 검증
                   4) flagCode6열 1행 OFF 원복 및 기본 암호 복구
    """
    code = AdminOpenDebugPage.FLAG_PW_MIN_LEN_8_CODE
    col = AdminOpenDebugPage.FLAG_PW_MIN_LEN_8_COL_IDX

    ensure_base_server_policy(
        server_session,
        psi_client,
        save_password=False,
        min_len_8=False,
        skip_username=False,
        win_login_action=False,
    )

    pw_7_current = "Qwe12!@"
    pw_7_new = "Abc12!@"
    pw_8_2cat = "Qweqweqw"
    pw_8_safe = "Qwe123!@"

    before_c, clicked_c, final_c = set_deploy_option_and_sync(
        server_session, psi_client, code, col, enabled=True, relaunch_client=True
    )
    assert before_c == "white", f"[8자정책 조치] OFF 초기 기대색='white', 실제={before_c!r}"
    assert clicked_c == "blue", f"[8자정책 조치] 클릭 직후 기대색='blue', 실제={clicked_c!r}"
    assert final_c == "yellow", f"[8자정책 조치] 저장 후 기대색='yellow', 실제={final_c!r}"

    ctrl = psi_client["ctrl"]
    pw_modal = PasswordChangeModalPage(ctrl.hwnd)

    try:
        # 1) 7자 3종으로 취약 상태 생성
        set_windows_password(pw_7_current)
        res_vuln = run_inspection_and_get_check05(psi_client, password=pw_7_current, use_reinspect=False)
        assert res_vuln["status"] == "취약", (
            f"[8자정책 조치] 7자 3종 기대='취약', 실제={res_vuln['status']!r}"
        )
        assert res_vuln["has_action_button"], "[8자정책 조치] 7자 취약 시 '조치' 버튼이 노출되어야 합니다."
        assert_detail_contains(res_vuln["detail_text"], *TOO_SHORT_8_SNIPPETS)

        score_map = get_server_policy_score_map(server_session, psi_client)
        item5_score = score_map[CHECK_NUM]

        # 2) '조치' 클릭 -> 제품 암호 변경 창 오픈
        click_check05_action_button(psi_client, expected_status="취약")
        assert pw_modal.wait_until_open(timeout=10.0), (
            "[8자정책 조치] 내PC보안점검 '윈도우 계정 암호 변경' 창이 열리지 않았습니다."
        )

        # 3) 8자 정책 기준 모달 유효성 검증: 7자 3종 및 8자 2종은 '변경' 비활성화
        pw_modal.fill_fields(pw_7_current, pw_7_new)
        assert not pw_modal.is_change_button_enabled(), (
            f"[8자정책 조치] 최소 8자 정책에서 7자 3종({pw_7_new}) 입력 시 '변경' 버튼이 비활성화되어야 합니다."
        )

        pw_modal.set_new_password_only(pw_8_2cat)
        assert not pw_modal.is_change_button_enabled(), (
            f"[8자정책 조치] 최소 8자 정책에서 8자 2종({pw_8_2cat}) 입력 시 '변경' 버튼이 비활성화되어야 합니다."
        )

        # 4) 8자 3종 입력 -> '변경' 버튼 활성화 및 실제 암호 변경 완료
        pw_modal.set_new_password_only(pw_8_safe)
        assert pw_modal.is_change_button_enabled(), (
            f"[8자정책 조치] 최소 8자 정책에서 8자 3종({pw_8_safe}) 입력 시 '변경' 버튼이 활성화되어야 합니다."
        )
        assert pw_modal.click_change(), "[8자정책 조치] '변경' 버튼 클릭 실패"

        assert pw_modal.wait_until_closed(timeout=12.0), (
            f"[8자정책 조치] 8자 암호 변경 완료 후 모달이 닫히지 않았습니다 "
            f"(에러={pw_modal.get_error_message()!r})"
        )
        pw_modal.dismiss_completion_alert_if_present(timeout=3.0)

        # 5) 변경된 8자 암호로 재점검 -> '안전' 전환 및 점수 복구 확인
        res_safe = run_inspection_and_get_check05(psi_client, password=pw_8_safe, use_reinspect=True)
        print(
            f">>> [8자정책 조치 재점검1] modal_appeared={res_safe.get('modal_appeared')}, "
            f"inspection_ran={res_safe.get('inspection_ran')}"
        )
        if not res_safe.get("inspection_ran"):
            print(
                ">>> [8자정책 조치] 재점검 버튼 클릭 후 실제 점검 미실행 감지 -> "
                "메인 탭에서 '▶ 점검 시작'으로 1회 재시도"
            )
            res_safe = run_inspection_and_get_check05(psi_client, password=pw_8_safe, use_reinspect=False)
            print(
                f">>> [8자정책 조치 재점검2] modal_appeared={res_safe.get('modal_appeared')}, "
                f"inspection_ran={res_safe.get('inspection_ran')}"
            )

        assert res_safe["status"] == "안전", (
            f"[8자정책 조치] 조치로 8자 암호 변경 후 재점검 기대='안전', 실제={res_safe['status']!r}"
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
        print(f">>> [8자정책 조치 항목 변동] {changed_rows}")

        expected_gain = calc_expected_score_delta(res_vuln["rows"], res_safe["rows"], score_map)
        actual_gain = res_safe["stats"]["score_num"] - res_vuln["stats"]["score_num"]
        assert res_safe["stats"]["vulnerable_num"] <= res_vuln["stats"]["vulnerable_num"] - 1, (
            f"[8자정책 조치] 상단 취약 건수 미감소: "
            f"{res_vuln['stats']['vulnerable_num']} -> {res_safe['stats']['vulnerable_num']} "
            f"(항목 변동={changed_rows})"
        )
        assert actual_gain == expected_gain and actual_gain >= item5_score, (
            f"[8자정책 조치] 취약->안전 가점 불일치: 기대={expected_gain:+d}점(5번 배점={item5_score}점), "
            f"실제={res_vuln['stats']['score_num']}->{res_safe['stats']['score_num']} ({actual_gain:+d}점, "
            f"항목 변동={changed_rows})"
        )
    finally:
        if pw_modal.is_open():
            pw_modal.click_cancel()
        off_before, off_clicked, off_final = set_deploy_option_and_sync(
            server_session, psi_client, code, col, enabled=False, relaunch_client=True
        )
        if off_before != off_final:
            assert off_before == "yellow"
            assert off_clicked == "red"
            assert off_final == "white"
        ensure_default_password()
