"""
[그룹 1: not_installed] 한글 미설치 기본 안전 상태 점검 테스트
- 대상 TC: 31_0001 (check_04_한글보안패치_TC.xlsx)
- 테스트 시작 시 한글이 이미 설치되어 있으면 패키지 Fixture(prepare_and_cleanup_hwp_package)가 먼저 제거합니다.
"""

import pytest

from tests.security_checks.check_04_한글보안패치.conftest import (
    NOT_INSTALLED_SNIPPETS,
    assert_detail_contains,
    run_inspection_and_get_check04,
    set_self_update_option_and_sync,
)
from tests.security_checks.check_04_한글보안패치.hwp_controller import (
    ensure_hwp_not_installed,
    is_hwp_installed,
)


@pytest.mark.check04
@pytest.mark.check04_not_installed
@pytest.mark.tier_b
def test_010_한글_미설치_안전상태_검증(server_session, psi_client):
    """[31_0001] 한컴오피스 한글 미설치 + 서버 자체 업데이트 OFF -> 안전, 미설치 문구, '상세보기' 버튼만 노출"""
    ensure_hwp_not_installed()
    assert not is_hwp_installed(), "[31_0001] 사전 조건 실패: 한컴오피스 한글이 설치되어 있습니다."

    # 기본값(flagCode 134217728 = OFF / 백색) 보장
    set_self_update_option_and_sync(server_session, psi_client, enabled=False)

    res = run_inspection_and_get_check04(psi_client, use_reinspect=False)
    assert res["status"] == "안전", f"[31_0001] 기대='안전', 실제={res['status']!r}"
    assert res["has_detail_button"] and not res["has_action_button"], (
        f"[31_0001] 미설치 안전 상태에서는 '상세보기' 버튼만 노출되어야 합니다 "
        f"(조치={res['has_action_button']}, 상세보기={res['has_detail_button']})"
    )
    assert_detail_contains(res["detail_text"], *NOT_INSTALLED_SNIPPETS)
