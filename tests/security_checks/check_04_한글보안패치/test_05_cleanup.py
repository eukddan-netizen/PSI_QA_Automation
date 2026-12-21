"""
[그룹 5: cleanup] 한글 2024 삭제 및 초기 미설치 안전 상태 원복 검증 테스트
- 대상 TC: 31_0014 (check_04_한글보안패치_TC.xlsx)
"""

import pytest

from tests.security_checks.check_04_한글보안패치.conftest import (
    NOT_INSTALLED_SNIPPETS,
    assert_detail_contains,
    run_inspection_and_get_check04,
)
from tests.security_checks.check_04_한글보안패치.hwp_controller import (
    ensure_hwp_not_installed,
    is_hwp_installed,
)


@pytest.mark.check04
@pytest.mark.check04_cleanup
@pytest.mark.tier_b
def test_010_한글2024_삭제후_재점검_미설치_안전원복_검증(psi_client):
    """[31_0014] 한글 2024 완전 제거 후 PSI 재점검 -> 안전, 미설치 문구, '상세보기' 버튼 노출 확인"""
    ensure_hwp_not_installed()
    assert not is_hwp_installed(), "[31_0014] 한글 2024 제거 후에도 OS에서 설치 상태가 감지됩니다."

    res = run_inspection_and_get_check04(psi_client, use_reinspect=True)
    assert res["status"] == "안전", f"[31_0014] 한글 2024 삭제 후 기대='안전', 실제={res['status']!r}"
    assert res["has_detail_button"] and not res["has_action_button"], (
        f"[31_0014] 한글 삭제 후 '상세보기' 버튼만 노출되어야 합니다 "
        f"(조치={res['has_action_button']}, 상세보기={res['has_detail_button']})"
    )
    assert_detail_contains(res["detail_text"], *NOT_INSTALLED_SNIPPETS)
