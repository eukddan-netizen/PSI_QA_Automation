"""
[그룹 2: detect] 한글 2024 신규 설치 직후 구버전 취약 탐지 및 점수 감점 연동 테스트
- 대상 TC: 31_0002 ~ 31_0003 (check_04_한글보안패치_TC.xlsx)
"""

import pytest

from tests.security_checks.check_04_한글보안패치.conftest import (
    CHECK_NUM,
    NOT_INSTALLED_SNIPPETS,
    PATCH_REQUIRED_SNIPPETS,
    assert_detail_contains,
    calc_expected_score_delta,
    get_server_policy_score_map,
    run_inspection_and_get_check04,
    set_self_update_option_and_sync,
)
from tests.security_checks.check_04_한글보안패치.hwp_controller import (
    ensure_hwp2024_outdated_installed,
    ensure_hwp_not_installed,
    get_hwp2024_version,
    is_hwp_installed,
)


@pytest.mark.check04
@pytest.mark.check04_detect
@pytest.mark.tier_b
def test_010_한글2024_설치직후_취약탐지_및_감점_점수연동(server_session, psi_client):
    """
    한글 2024 구버전 설치 직후 취약 탐지, '조치' 버튼 노출 및 배점 감점 검증

    [31_0002] HWP2024_NH 설치 직후(업데이트 필요 상태) 점검 -> 취약, 업데이트 가능 문구·버전, '조치' 버튼 노출
    [31_0003] 미설치(안전) -> 한글 2024 구버전(취약) 전환 시 취약 건수 +1 및 서버 4번 배점만큼 감점 일치 확인
    """
    set_self_update_option_and_sync(server_session, psi_client, enabled=False)

    # 1) 미설치(안전) 기준 스냅샷 확보
    ensure_hwp_not_installed()
    res_base = run_inspection_and_get_check04(psi_client, use_reinspect=True)
    assert res_base["status"] == "안전", f"[31_0002 사전] 미설치 기대='안전', 실제={res_base['status']!r}"
    assert_detail_contains(res_base["detail_text"], *NOT_INSTALLED_SNIPPETS)

    score_map = get_server_policy_score_map(server_session, psi_client)
    item4_score = score_map[CHECK_NUM]
    print(f">>> [31_0003] 서버 정책 4번 항목 배점: {item4_score}점")

    # 2) 한글 2024 구버전 신규 설치 (업데이트 필요 상태)
    installed_ver = ensure_hwp2024_outdated_installed(force_reinstall=False)
    assert is_hwp_installed(), "[31_0002] 한글 2024 설치 후 OS에서 감지되지 않습니다."
    print(f">>> [31_0002] 한글 2024 신규 설치 완료 (설치 버전={installed_ver or get_hwp2024_version()!r})")

    # 3) 업데이트 전 점검 진행 -> 취약 + 업데이트 안내 문구 + 조치 버튼 확인
    res_vuln = run_inspection_and_get_check04(psi_client, use_reinspect=True)
    assert res_vuln["status"] == "취약", (
        f"[31_0002] 한글 2024 설치 직후 기대='취약', 실제={res_vuln['status']!r}"
    )
    assert res_vuln["has_action_button"], (
        f"[31_0002] 취약 상태에서 '조치' 버튼이 노출되지 않았습니다 (버튼={res_vuln['button_name']!r})"
    )
    assert_detail_contains(res_vuln["detail_text"], *PATCH_REQUIRED_SNIPPETS)
    assert "->" in res_vuln["detail_text"] or "2024" in res_vuln["detail_text"], (
        f"[31_0002] 진단결과 상세에 대상 제품/버전 정보가 없습니다: {res_vuln['detail_text']!r}"
    )

    # 4) [31_0003] 안전 -> 취약 전환 시 취약 건수 +1 및 서버 4번 배점만큼 감점 일치 검증
    expected_drop = calc_expected_score_delta(res_base["rows"], res_vuln["rows"], score_map)
    actual_drop = res_vuln["stats"]["score_num"] - res_base["stats"]["score_num"]
    assert res_vuln["stats"]["vulnerable_num"] >= res_base["stats"]["vulnerable_num"] + 1, (
        f"[31_0003] 상단 취약 건수가 증가하지 않았습니다: "
        f"{res_base['stats']['vulnerable_num']} -> {res_vuln['stats']['vulnerable_num']}"
    )
    assert actual_drop == expected_drop and actual_drop <= -item4_score, (
        f"[31_0003] 안전->취약 감점 불일치: 기대변화={expected_drop:+d}점(4번 배점={item4_score}점), "
        f"실제={res_base['stats']['score_num']}->{res_vuln['stats']['score_num']} ({actual_drop:+d}점)"
    )
