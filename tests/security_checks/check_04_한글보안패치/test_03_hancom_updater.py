"""
[그룹 3: updater] 조치 방식 1 - 한컴 업데이터 열기 (서버 /openDebug flagCode 134217728 ON) 테스트
- 대상 TC: 31_0004 ~ 31_0008 (check_04_한글보안패치_TC.xlsx)
"""

import pytest

from tests.security_checks.check_04_한글보안패치.conftest import (
    CHECK_NUM,
    PATCH_REQUIRED_SNIPPETS,
    UP_TO_DATE_SNIPPETS,
    assert_detail_contains,
    calc_expected_score_delta,
    click_check04_action_button,
    get_server_policy_score_map,
    handle_psi_self_update_modal,
    run_inspection_and_get_check04,
    set_self_update_option_and_sync,
)
from tests.security_checks.check_04_한글보안패치.hwp_controller import (
    close_hancom_updater,
    ensure_hwp2024_outdated_installed,
    get_hwp2024_version,
    parse_version_tuple,
    run_hancom_updater_patch,
    wait_for_hancom_updater,
)


@pytest.mark.check04
@pytest.mark.check04_updater
@pytest.mark.tier_b
def test_010_자체업데이트옵션_ON_색상전환_및_한컴업데이터_열기_미진행취약유지(server_session, psi_client):
    """
    자체 업데이트 옵션(134217728) ON, 한컴 업데이터 열기·미진행 취약 유지 및 OFF 원복

    [31_0004] /openDebug > 배포서버 옵션 관리 > flagCode 134217728 클릭(파란색) -> 저장(노란색) + 정책 동기화
    [31_0005] 자체 업데이트 ON 상태에서 4번 '조치' 클릭 -> 안내/확인 모달 처리 -> 한컴 업데이터 정상 실행 확인
    [31_0006] 한컴 업데이터에서 업데이트를 진행하지 않고 닫기 후 재점검 -> 취약 및 '조치' 버튼 유지 확인
    [31_0008] /openDebug flagCode 134217728 재클릭(빨간색) -> 저장(백색) 해제 원복 및 정책 동기화 확인
    """
    # 한글 2024 구버전 설치 상태 확보
    ensure_hwp2024_outdated_installed(force_reinstall=False)
    ver_before = get_hwp2024_version()

    # [31_0004] 우선 OFF(백색) 상태에서 시작해 백색 -> 파란색 -> 노란색 색상 전환을 정밀 검증
    set_self_update_option_and_sync(server_session, psi_client, enabled=False, relaunch_client=False)
    before_c, clicked_c, final_c = set_self_update_option_and_sync(
        server_session, psi_client, enabled=True, relaunch_client=True
    )
    assert before_c == "white", f"[31_0004] OFF 초기 기대색='white', 실제={before_c!r}"
    assert clicked_c == "blue", f"[31_0004] 클릭 직후 기대색='blue', 실제={clicked_c!r}"
    assert final_c == "yellow", f"[31_0004] 저장 후 기대색='yellow', 실제={final_c!r}"

    try:
        # 정책 반영 후 점검 -> 취약 확인
        res_vuln = run_inspection_and_get_check04(psi_client, use_reinspect=False)
        assert res_vuln["status"] == "취약", f"[31_0005 사전] 기대='취약', 실제={res_vuln['status']!r}"

        # [31_0005] '조치' 클릭 -> 자체 업데이트 안내/확인 모달 처리 -> 한컴 업데이터 창 실행 감지
        close_hancom_updater()
        click_check04_action_button(psi_client)
        modal_txt = handle_psi_self_update_modal(psi_client, timeout=15.0)
        assert any(k in modal_txt for k in ("한컴 업데이트", "자체 업데이트", "한컴오피스")), (
            f"[31_0005] 자체 업데이트 안내/확인 모달 문구가 기대와 다릅니다: {modal_txt!r}"
        )
        assert "실패" not in modal_txt, (
            f"[31_0005] 자체 업데이트 실행 실패 안내가 표시되었습니다: {modal_txt!r}"
        )
        updater_win = wait_for_hancom_updater(timeout=45.0)
        assert updater_win is not None, "[31_0005] 한컴 업데이터 창이 실행되지 않았습니다."

        # [31_0006] 업데이트 미진행(창 닫기) -> 재점검 시 취약 유지 및 버전 변화 없음
        close_hancom_updater()
        res_still_vuln = run_inspection_and_get_check04(psi_client, use_reinspect=True)
        assert res_still_vuln["status"] == "취약", (
            f"[31_0006] 한컴 업데이터 미진행 후 기대='취약', 실제={res_still_vuln['status']!r}"
        )
        assert res_still_vuln["has_action_button"], "[31_0006] 취약 유지 시 '조치' 버튼이 남아 있어야 합니다."
        assert_detail_contains(res_still_vuln["detail_text"], *PATCH_REQUIRED_SNIPPETS)
        assert get_hwp2024_version() == ver_before, (
            f"[31_0006] 업데이터 취소 후 버전이 예기치 않게 변경되었습니다: {ver_before!r} -> {get_hwp2024_version()!r}"
        )
    finally:
        # [31_0008] /openDebug flagCode 134217728 해제(노란색 -> 빨간색 -> 백색) 원복 검증
        close_hancom_updater()
        off_before, off_clicked, off_final = set_self_update_option_and_sync(
            server_session, psi_client, enabled=False, relaunch_client=True
        )
        assert off_before == "yellow", f"[31_0008] ON 해제 전 기대색='yellow', 실제={off_before!r}"
        assert off_clicked == "red", f"[31_0008] 재클릭 직후 기대색='red', 실제={off_clicked!r}"
        assert off_final == "white", f"[31_0008] 저장 후 해제 기대색='white', 실제={off_final!r}"


@pytest.mark.check04
@pytest.mark.check04_updater
@pytest.mark.tier_b
@pytest.mark.skip(reason="한컴 업데이터 서버 연결 불가(외부 업데이터 이슈)로 실제 업데이트 조치 스킵")
def test_020_한컴업데이터_실제업데이트_안전전환_점수복구_및_옵션_OFF원복(server_session, psi_client):
    """
    한컴 업데이터 실제 패치 완료(미재부팅) -> 버전 상승·안전 전환·가점 및 옵션 OFF 원복

    [31_0007] 한컴 업데이터로 실제 업데이트 완료(재부팅 안 함) -> 버전 상승, 안전 전환, 취약 -1 및 배점 가점 확인
    [31_0008] /openDebug flagCode 134217728 재클릭(빨간색) -> 저장(백색) 해제 원복 및 정책 동기화 확인
    """
    ensure_hwp2024_outdated_installed(force_reinstall=False)
    set_self_update_option_and_sync(server_session, psi_client, enabled=True, relaunch_client=True)

    # 취약 기준 스냅샷 확보
    res_vuln = run_inspection_and_get_check04(psi_client, use_reinspect=True)
    if res_vuln["status"] != "취약":
        # 이미 최신 상태였다면 구버전 재설치 후 취약 상태 확보
        ensure_hwp2024_outdated_installed(force_reinstall=True)
        res_vuln = run_inspection_and_get_check04(psi_client, use_reinspect=True)
    assert res_vuln["status"] == "취약", f"[31_0007 사전] 기대='취약', 실제={res_vuln['status']!r}"

    score_map = get_server_policy_score_map(server_session, psi_client)
    item4_score = score_map[CHECK_NUM]

    try:
        # [31_0007] '조치' 클릭 -> 자체 업데이트 안내/확인 모달 처리 -> 한컴 업데이터 실제 업데이트 완료 (재부팅 안내 시 '아니오')
        close_hancom_updater()
        click_check04_action_button(psi_client)
        handle_psi_self_update_modal(psi_client, timeout=15.0)
        patch_res = run_hancom_updater_patch(timeout=600.0)

        before_v = parse_version_tuple(patch_res["before_version"])
        after_v = parse_version_tuple(patch_res["after_version"])
        if before_v and after_v:
            assert after_v > before_v, (
                f"[31_0007] 한컴 업데이터 완료 후 한글 버전이 상승하지 않았습니다: "
                f"{patch_res['before_version']!r} -> {patch_res['after_version']!r}"
            )

        res_safe = run_inspection_and_get_check04(psi_client, use_reinspect=True)
        assert res_safe["status"] == "안전", (
            f"[31_0007] 한컴 업데이터 완료 후 기대='안전', 실제={res_safe['status']!r}"
        )
        assert res_safe["has_detail_button"] and not res_safe["has_action_button"], (
            f"[31_0007] 안전 전환 후 '상세보기' 버튼만 노출되어야 합니다 "
            f"(조치={res_safe['has_action_button']}, 상세보기={res_safe['has_detail_button']})"
        )
        assert_detail_contains(res_safe["detail_text"], *UP_TO_DATE_SNIPPETS)

        expected_gain = calc_expected_score_delta(res_vuln["rows"], res_safe["rows"], score_map)
        actual_gain = res_safe["stats"]["score_num"] - res_vuln["stats"]["score_num"]
        assert res_safe["stats"]["vulnerable_num"] <= res_vuln["stats"]["vulnerable_num"] - 1, (
            f"[31_0007] 상단 취약 건수가 감소하지 않았습니다: "
            f"{res_vuln['stats']['vulnerable_num']} -> {res_safe['stats']['vulnerable_num']}"
        )
        assert actual_gain == expected_gain and actual_gain >= item4_score, (
            f"[31_0007] 취약->안전 가점 불일치: 기대변화={expected_gain:+d}점(4번 배점={item4_score}점), "
            f"실제={res_vuln['stats']['score_num']}->{res_safe['stats']['score_num']} ({actual_gain:+d}점)"
        )
    finally:
        # [31_0008] /openDebug flagCode 134217728 해제(노란색 -> 빨간색 -> 백색) 원복 검증
        before_c, clicked_c, final_c = set_self_update_option_and_sync(
            server_session, psi_client, enabled=False, relaunch_client=True
        )
        assert before_c == "yellow", f"[31_0008] ON 해제 전 기대색='yellow', 실제={before_c!r}"
        assert clicked_c == "red", f"[31_0008] 재클릭 직후 기대색='red', 실제={clicked_c!r}"
        assert final_c == "white", f"[31_0008] 저장 후 해제 기대색='white', 실제={final_c!r}"
