"""
[그룹 4: agent] 조치 방식 2 - 에이전트로 패치 설치 [디폴트] (서버 flagCode 134217728 OFF) 테스트
- 대상 TC: 31_0009 ~ 31_0013 (check_04_한글보안패치_TC.xlsx)
"""

import time
import pytest

from tests.security_checks.check_04_한글보안패치.conftest import (
    CHECK_NUM,
    PATCH_REQUIRED_SNIPPETS,
    UP_TO_DATE_SNIPPETS,
    assert_detail_contains,
    calc_expected_score_delta,
    click_check04_action_button,
    get_server_policy_score_map,
    handle_psi_agent_install_confirm_modal,
    run_inspection_and_get_check04,
    set_self_update_option_and_sync,
)
from tests.security_checks.check_04_한글보안패치.hwp_controller import (
    cancel_hwp_patch_wizard,
    complete_hwp_patch_wizard_without_reboot,
    ensure_hwp2024_outdated_installed,
    find_hwp_patch_wizard_window,
    get_hwp2024_version,
    parse_version_tuple,
    snapshot_window_hwnds,
    wait_for_hwp_patch_wizard,
)


def _prepare_outdated_hwp2024_for_agent(server_session, psi_client):
    """flagCode 134217728=OFF(백색) 및 한글 2024 구버전(취약) 상태 보장"""
    set_self_update_option_and_sync(server_session, psi_client, enabled=False, relaunch_client=True)
    ensure_hwp2024_outdated_installed(force_reinstall=False)
    res = run_inspection_and_get_check04(psi_client, use_reinspect=True)
    if res["status"] != "취약":
        # 이전 그룹(31_0007 한컴 업데이터 실제 패치)으로 최신 상태인 경우 구버전 재설치
        print(">>> [그룹 4 준비] 한글 2024가 이미 최신 상태 -> 구버전 재설치 수행")
        ensure_hwp2024_outdated_installed(force_reinstall=True)
        res = run_inspection_and_get_check04(psi_client, use_reinspect=True)
    assert res["status"] == "취약", f"[그룹 4 사전] 기대='취약', 실제={res['status']!r}"
    return res


@pytest.mark.check04
@pytest.mark.check04_agent
@pytest.mark.tier_b
def test_010_에이전트패치_설치확인창_취소_및_패치마법사_중도취소(server_session, psi_client):
    """
    에이전트 패치 설치 확인 창 취소('아니오') 및 패치 마법사 중도 취소 시 취약 유지 검증

    [31_0009] '조치' 클릭 -> 설치 확인 창 출력 확인 후 '아니오(취소)' -> 패치 미실행 및 취약 유지
    [31_0010] '조치' 클릭 -> 설치 확인 창 '예(확인)' -> 수초~수십초 후 한글 2024 패치 마법사 실행
    [31_0011] 패치 마법사 진행 중 '취소' -> 재점검 시 취약/조치 유지 및 버전 변화 없음
    """
    _prepare_outdated_hwp2024_for_agent(server_session, psi_client)
    ver_before = get_hwp2024_version()

    # [31_0009] 설치 확인 창 출력 후 '아니오(취소)' 선택
    baseline_hwnds = snapshot_window_hwnds()
    click_check04_action_button(psi_client)
    cancel_modal_txt = handle_psi_agent_install_confirm_modal(psi_client, confirm=False, timeout=15.0)
    assert cancel_modal_txt, "[31_0009] 설치 확인 창이 정상적으로 감지되지 않았습니다."

    time.sleep(3.0)
    assert find_hwp_patch_wizard_window(baseline_hwnds=baseline_hwnds) is None, (
        "[31_0009] 설치 확인 창에서 '아니오(취소)'를 선택했으나 패치 마법사가 실행되었습니다."
    )
    res_after_no = run_inspection_and_get_check04(psi_client, use_reinspect=True)
    assert res_after_no["status"] == "취약" and res_after_no["has_action_button"], (
        f"[31_0009] 취소 후 기대='취약'+'조치', 실제={res_after_no['status']!r}/{res_after_no['button_name']!r}"
    )

    # [31_0010] 설치 확인 창 '예(확인)' 선택 -> 한글 2024 패치 마법사 실행 확인
    baseline_hwnds = snapshot_window_hwnds()
    click_check04_action_button(psi_client)
    confirm_modal_txt = handle_psi_agent_install_confirm_modal(psi_client, confirm=True, timeout=15.0)
    assert confirm_modal_txt, "[31_0010] 설치 확인 창 확인 처리 실패"

    wizard_info = wait_for_hwp_patch_wizard(baseline_hwnds=baseline_hwnds, timeout=420.0)
    assert wizard_info is not None, "[31_0010] 한글 2024 패치 마법사가 실행되지 않았습니다."

    # [31_0011] 패치 마법사 진행 중 '취소' -> 재점검 시 취약 유지 및 버전 불변
    cancel_hwp_patch_wizard(wizard_info, timeout=60.0)
    res_after_cancel = run_inspection_and_get_check04(psi_client, use_reinspect=True)
    assert res_after_cancel["status"] == "취약" and res_after_cancel["has_action_button"], (
        f"[31_0011] 패치 마법사 중도 취소 후 기대='취약'+'조치', "
        f"실제={res_after_cancel['status']!r}/{res_after_cancel['button_name']!r}"
    )
    assert_detail_contains(res_after_cancel["detail_text"], *PATCH_REQUIRED_SNIPPETS)
    assert get_hwp2024_version() == ver_before, (
        f"[31_0011] 패치 중도 취소 후 버전이 변경되었습니다: {ver_before!r} -> {get_hwp2024_version()!r}"
    )


@pytest.mark.check04
@pytest.mark.check04_agent
@pytest.mark.tier_b
def test_020_에이전트패치_완료_미재부팅_버전상승_안전전환_및_점수복구(server_session, psi_client):
    """
    에이전트 패치 마법사 완료(미재부팅) -> 버전 상승, 안전 전환 및 배점 가점 검증

    [31_0012] '조치' > '예' -> 한글 2024 패치 마법사 완료 진행 -> 재부팅 안내 시 '아니오(미진행)' 선택
    [31_0013] 재부팅 미진행 상태에서 버전 상승 확인 및 재점검 -> 안전, 최신 문구, 취약 -1 및 배점 가점 일치
    """
    res_vuln = _prepare_outdated_hwp2024_for_agent(server_session, psi_client)
    score_map = get_server_policy_score_map(server_session, psi_client)
    item4_score = score_map[CHECK_NUM]
    print(f">>> [31_0013] 서버 정책 4번 항목 배점: {item4_score}점")

    # [31_0012] '조치' > '예' -> 패치 마법사 끝까지 설치 -> 재부팅 안내 시 '아니오'
    baseline_hwnds = snapshot_window_hwnds()
    click_check04_action_button(psi_client)
    handle_psi_agent_install_confirm_modal(psi_client, confirm=True, timeout=15.0)
    wizard_info = wait_for_hwp_patch_wizard(baseline_hwnds=baseline_hwnds, timeout=420.0)
    patch_res = complete_hwp_patch_wizard_without_reboot(wizard_info, timeout=600.0)

    # [31_0013] 한글 2024 버전 상승 및 재점검 안전/점수 가점 검증
    before_v = parse_version_tuple(patch_res["before_version"])
    after_v = parse_version_tuple(patch_res["after_version"])
    if before_v and after_v:
        assert after_v > before_v, (
            f"[31_0013] 에이전트 패치 완료 후 한글 2024 버전이 상승하지 않았습니다: "
            f"{patch_res['before_version']!r} -> {patch_res['after_version']!r}"
        )

    res_safe = run_inspection_and_get_check04(psi_client, use_reinspect=True)
    assert res_safe["status"] == "안전", (
        f"[31_0013] 패치 완료(재부팅 미진행) 후 기대='안전', 실제={res_safe['status']!r}"
    )
    assert res_safe["has_detail_button"] and not res_safe["has_action_button"], (
        f"[31_0013] 안전 전환 후 '상세보기' 버튼만 노출되어야 합니다 "
        f"(조치={res_safe['has_action_button']}, 상세보기={res_safe['has_detail_button']})"
    )
    assert_detail_contains(res_safe["detail_text"], *UP_TO_DATE_SNIPPETS)

    expected_gain = calc_expected_score_delta(res_vuln["rows"], res_safe["rows"], score_map)
    actual_gain = res_safe["stats"]["score_num"] - res_vuln["stats"]["score_num"]
    assert res_safe["stats"]["vulnerable_num"] <= res_vuln["stats"]["vulnerable_num"] - 1, (
        f"[31_0013] 상단 취약 건수가 감소하지 않았습니다: "
        f"{res_vuln['stats']['vulnerable_num']} -> {res_safe['stats']['vulnerable_num']}"
    )
    assert actual_gain == expected_gain and actual_gain >= item4_score, (
        f"[31_0013] 취약->안전 가점 불일치: 기대변화={expected_gain:+d}점(4번 배점={item4_score}점), "
        f"실제={res_vuln['stats']['score_num']}->{res_safe['stats']['score_num']} ({actual_gain:+d}점)"
    )
