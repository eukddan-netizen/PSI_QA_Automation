"""
1. 바이러스 백신 설치 및 실행 여부 점검 공통 Fixture 및 헬퍼
- server_session: 가시(Visible) Chrome 기반 관리자 웹(/pcsafeVirusVaccine, /pcsafeManage) 세션
- psi_client: 내PC보안점검 클라이언트 앱 세션 (서버 정책 동기화용 relaunch 지원)
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, List

import pytest
from playwright.sync_api import sync_playwright

from common.os_utils import require_admin
from core.app_controller import AppController
from core.desktop_utils import launch_visible_chrome
from pages.client.inspection_result_page import InspectionResultPage
from pages.client.main_page import MainPage
from pages.server.pcsafe_manage_page import AdminPcsafeManagePage
from pages.server.pcsafe_virus_vaccine_page import AdminPcsafeVirusVaccinePage
from tests.security_checks.check_01_바이러스백신.antivirus_controller import (
    DEFENDER_NAME,
    DefenderTamperProtectedError,
    close_windows_security_windows,
    ensure_installed_suite,
    find_av_state,
    get_antivirus_state_map,
    is_alyac_installed,
    is_v3_installed,
    set_defender_realtime,
)

CHECK_NUM = 1
ITEM_KEYWORD = "바이러스 백신 설치 및 실행"
AUTO_INSTALL = os.environ.get("PSI_AV_AUTO_INSTALL", "1") == "1"
_RUN_FINAL_AV_CLEANUP = False


def schedule_final_av_cleanup() -> None:
    """
    check_01 전체 시나리오의 마지막 테스트(test_05_v3_lite::test_030)가 실행되었음을 표시하여,
    패키지 종료 시 V3/알약을 모두 삭제(디폴트 상태 복원)하도록 예약합니다.
    """
    global _RUN_FINAL_AV_CLEANUP
    _RUN_FINAL_AV_CLEANUP = True


@pytest.fixture(scope="package", autouse=True)
def cleanup_third_party_antivirus_after_package():
    """
    1번 항목(바이러스 백신)의 마지막 테스트(test_05_v3_lite::test_030)까지
    실행이 완료된 경우에만 PC에 설치된 타사 백신(V3 Lite, 알약)을 모두 제거하여
    Windows Defender 단독(디폴트) 상태로 원복합니다.
    - 3. 알약 단독 / 4. 복수 백신 / 개별 테스트 실행 중에는 다음 테스트에서
      설치된 백신을 그대로 재사용할 수 있도록 삭제하지 않습니다.
    """
    global _RUN_FINAL_AV_CLEANUP
    _RUN_FINAL_AV_CLEANUP = False
    yield
    should_cleanup = _RUN_FINAL_AV_CLEANUP
    _RUN_FINAL_AV_CLEANUP = False
    if not AUTO_INSTALL or not should_cleanup:
        return

    has_v3 = is_v3_installed()
    has_alyac = is_alyac_installed()
    if not has_v3 and not has_alyac:
        print(">>> [최종 종료 원복] V3/알약 미설치(디폴트 상태) 확인 완료")
        return

    print(
        f">>> [최종 종료 원복] 타사 백신 제거 시작 "
        f"(현재 상태: V3={has_v3}, 알약={has_alyac} -> 디폴트: V3/알약 모두 삭제)"
    )
    try:
        ensure_installed_suite(need_v3=False, need_alyac=False)
        if find_av_state(DEFENDER_NAME) != "ON":
            try:
                set_defender_realtime(True)
            except (DefenderTamperProtectedError, Exception) as exc:
                print(f">>> [경고] 최종 종료 시 Defender ON 복구 스킵: {exc}")
        print(
            f">>> [최종 종료 원복] V3/알약 삭제 완료 "
            f"(최종 OS 백신 상태: {get_antivirus_state_map()})"
        )
    except Exception as exc:
        print(f">>> [경고] 최종 종료 시 V3/알약 제거 중 오류: {exc}")


@pytest.fixture(scope="package")
def server_session():
    """
    관리자 웹(/pcsafeVirusVaccine, /pcsafeManage) 가시(Visible) Chrome Playwright 세션.
    - 사용자 모니터에 실제 Chrome 창을 띄워 백신 등록/삭제 및 정책 조회 과정을 실시간으로 확인할 수 있습니다.
    - 패키지 종료 시(예외/중단 포함) 원래 지정 백신 목록으로 원복하고 자동화 전용 Chrome 창만 종료합니다.
    """
    proc = launch_visible_chrome(port=9222)
    try:
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
            context = browser.contexts[0]
            page = context.pages[0] if context.pages else context.new_page()

            vaccine_page = AdminPcsafeVirusVaccinePage(page)
            manage_page = AdminPcsafeManagePage(page)
            vaccine_page.login()

            with vaccine_page.preserve_vaccines() as original_vaccines:
                try:
                    yield {
                        "page": page,
                        "vaccine_page": vaccine_page,
                        "manage_page": manage_page,
                        "original_vaccines": original_vaccines,
                    }
                finally:
                    pass
            try:
                browser.close()
            except Exception:
                pass
    finally:
        try:
            proc.terminate()
        except Exception:
            pass


@pytest.fixture(scope="package")
def psi_client():
    """내PC보안점검 클라이언트 앱 세션 Fixture (서버 정책 동기화용 relaunch 지원)"""
    state: Dict[str, Any] = {}

    def _start() -> None:
        ctrl = AppController()
        ctrl.launch(timeout=20)
        assert ctrl.hwnd, "내PC보안점검(taKeeper.exe) 메인 윈도우 핸들(HWND) 획득 실패"
        main_page = MainPage(ctrl.hwnd)
        main_page.wait_for_main_ready(timeout=20.0)
        result_page = InspectionResultPage(ctrl.hwnd)
        state["ctrl"] = ctrl
        state["main_page"] = main_page
        state["result_page"] = result_page

    def _relaunch() -> None:
        close_windows_security_windows()
        ctrl = state.get("ctrl")
        if ctrl is not None:
            try:
                ctrl.close()
            except Exception:
                pass
        time.sleep(1.5)
        try:
            _start()
        except TimeoutError:
            time.sleep(2.0)
            _start()

    state["relaunch"] = _relaunch
    _start()
    try:
        yield state
    finally:
        close_windows_security_windows()
        try:
            from tests.security_checks.check_01_바이러스백신.antivirus_controller import (
                dismiss_v3_popups_and_browser,
            )
            dismiss_v3_popups_and_browser()
        except Exception:
            pass
        ctrl = state.get("ctrl")
        if ctrl is not None:
            try:
                ctrl.close()
            except Exception:
                pass


def get_check01_full_detail_text(result_page: InspectionResultPage, timeout: float = 5.0) -> str:
    """
    1번 항목 '상세보기' 모달을 열어 '・진단결과' 본문의 Text 및 ListItem 항목을 모두 수집한 뒤 모달을 닫습니다.
    """
    win = result_page._get_app_window()
    desc = list(win.descendants())
    target_idx = result_page._find_item_Anchor_index(desc, check_num=CHECK_NUM)
    if target_idx == -1:
        return ""

    detail_btn = None
    for j in range(target_idx, min(len(desc), target_idx + 14)):
        elem = desc[j]
        nm = (elem.element_info.name or "").strip()
        ct = elem.element_info.control_type
        cls = elem.element_info.class_name or ""
        if j > target_idx + 2 and ct == "DataItem" and cls == "col-number":
            break
        if ct == "Button" and nm == "상세보기":
            detail_btn = elem
            break
    if detail_btn is None:
        return ""

    try:
        detail_btn.invoke()
    except Exception:
        result_page._click_element(detail_btn)

    collected_text = ""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            win_modal = result_page._get_app_window()
            items = [
                (d.element_info.control_type, (d.element_info.name or "").strip())
                for d in win_modal.descendants()
                if d.element_info.control_type in ("Text", "ListItem")
                and (d.element_info.name or "").strip()
            ]
            diag_idx = next(
                (i for i, (_, t) in enumerate(items) if t.lstrip("・•·∙ ").strip() == "진단결과"),
                None,
            )
            if diag_idx is not None:
                section_titles = ("조치방법", "조치 방법", "점검기준", "점검 기준", "점검내용", "점검 내용")
                lines: List[str] = []
                for k in range(diag_idx + 1, len(items)):
                    _, cur = items[k]
                    if cur.startswith("・"):
                        break
                    stripped = cur.lstrip("・•·∙ ").strip()
                    if any(stripped.startswith(title) for title in section_titles):
                        break
                    if cur not in lines:
                        lines.append(cur)
                collected_text = "\n".join(lines).strip()

                for b in win_modal.descendants(control_type="Button"):
                    if (b.element_info.name or "").strip() in ("확인", "닫기"):
                        try:
                            b.invoke()
                        except Exception:
                            result_page._click_element(b)
                        break
                time.sleep(0.3)
                break
        except Exception:
            pass
        time.sleep(0.2)
    return collected_text


def set_server_vaccines_and_sync(
    server_session: Dict[str, Any],
    psi_client: Dict[str, Any],
    names: List[str],
    relaunch_client: bool = True,
) -> None:
    """서버 지정 백신 목록을 변경하고 클라이언트 정책 동기화(앱 재실행)를 수행합니다."""
    vaccine_page: AdminPcsafeVirusVaccinePage = server_session["vaccine_page"]
    before = vaccine_page.get_registered_vaccines()
    after = vaccine_page.set_registered_vaccines(names)
    if relaunch_client and set(before) != set(after):
        print(f">>> [정책 동기화] 서버 지정 백신 변경({before} -> {after}) -> 클라이언트 재실행")
        psi_client["relaunch"]()


def run_inspection_and_get_check01(
    psi_client: Dict[str, Any],
    use_reinspect: bool = False,
) -> Dict[str, Any]:
    """점검(또는 재점검)을 수행하고 1번 항목의 상태, 버튼명, 상세 문구, 요약, 전체 행을 반환합니다."""
    main_page: MainPage = psi_client["main_page"]
    result_page: InspectionResultPage = psi_client["result_page"]

    if use_reinspect and result_page.get_active_tab_name() == "점검결과":
        result_page.click_reinspect(timeout=30.0)
    else:
        if result_page.get_active_tab_name() != "메인":
            main_page.navigate_to_tab("메인")
            main_page.wait_for_main_ready(timeout=15.0)
        main_page.click_start_inspection()
        main_page.wait_for_inspection_and_result_tab(timeout=35.0)
        result_page.navigate_to_results(timeout=15.0)

    stats = result_page.get_summary_stats()
    rows = result_page.get_all_result_rows()
    status, btn = result_page.get_item_info(item_name=ITEM_KEYWORD, check_num=CHECK_NUM)
    btn_name = btn.element_info.name if btn else None
    detail_text = get_check01_full_detail_text(result_page)

    print(
        f">>> [Check01 결과] 상태={status!r}, 버튼={btn_name!r}, "
        f"요약={stats}, 진단결과={detail_text!r}"
    )
    return {
        "status": status,
        "button_name": btn_name,
        "detail_text": detail_text,
        "stats": stats,
        "rows": rows,
    }


def assert_detail_contains(detail_text: str, *expected_snippets: str) -> None:
    """진단결과 상세 문구에 기대 키워드가 모두 포함되어 있는지 검증합니다."""
    for snippet in expected_snippets:
        assert snippet in detail_text, (
            f"진단결과 상세 문구에 기대 문자열({snippet!r})이 없습니다.\n실제 문구: {detail_text!r}"
        )
    print(f">>> [진단결과 검증] 상세보기 키워드 포함 확인: {expected_snippets}")


def click_check01_remediate_button(result_page: InspectionResultPage) -> None:
    """1번 항목의 '조치' 버튼 클릭 (Windows 보안 > 홈 오픈 트리거)"""
    close_windows_security_windows()
    status, btn = result_page.get_item_info(item_name=ITEM_KEYWORD, check_num=CHECK_NUM)
    assert btn is not None and btn.element_info.name == "조치", (
        f"1번 항목에서 '조치' 버튼을 찾을 수 없습니다 (현재 상태={status!r}, "
        f"버튼={btn.element_info.name if btn else None!r})"
    )
    result_page._click_element(btn)


def get_server_policy_score_map(
    server_session: Dict[str, Any],
    psi_client: Dict[str, Any],
) -> Dict[int, int]:
    """관리자 웹(/pcsafeManage)에서 현재 PC 부서 정책의 전체 점검 항목 번호별 배점 맵({no: score}) 조회"""
    result_page: InspectionResultPage = psi_client["result_page"]
    user_info = result_page.get_user_info()
    dept_name = (user_info.get("department") or "").strip()

    manage_page: AdminPcsafeManagePage = server_session["manage_page"]
    manage_page.goto_pcsafe_manage()
    if dept_name:
        policy_name = manage_page.get_department_policy(dept_name)
        manage_page.select_policy(policy_name)
    items = manage_page.get_all_policy_items()
    score_map = {int(item["no"]): int(item["score"]) for item in items}
    assert CHECK_NUM in score_map, f"/pcsafeManage에서 1번 항목 배점을 찾지 못했습니다: {items[:3]}"
    return score_map


def calc_expected_score_delta(
    before_rows: List[Dict[str, Any]],
    after_rows: List[Dict[str, Any]],
    score_map: Dict[int, int],
) -> int:
    """두 점검 결과 테이블 스냅샷 간 상태 변화에 따른 서버 배점 기준 기대 점수 변화량을 계산합니다."""
    before_map = {int(r["no"]): r["status"] for r in before_rows}
    after_map = {int(r["no"]): r["status"] for r in after_rows}
    delta = 0
    for no, after_st in after_map.items():
        before_st = before_map.get(no)
        if before_st == after_st:
            continue
        pts = score_map.get(no, 0)
        if before_st == "안전" and after_st != "안전":
            delta -= pts
        elif before_st != "안전" and after_st == "안전":
            delta += pts
    return delta


def prepare_suite(need_v3: bool, need_alyac: bool, suite_label: str) -> None:
    """목표 Suite 백신 설치 상태 준비 (AUTO_INSTALL=False이면 미일치 시 skip)"""
    require_admin(f"{suite_label} 실행에는 Windows 관리자 권한이 필요합니다.")
    has_v3 = is_v3_installed()
    has_alyac = is_alyac_installed()
    if has_v3 != need_v3 or has_alyac != need_alyac:
        if not AUTO_INSTALL:
            pytest.skip(
                f"[{suite_label}] 현재 PC 백신 상태(V3={has_v3}, 알약={has_alyac})가 "
                f"요구 상태(V3={need_v3}, 알약={need_alyac})와 다릅니다. "
                "자동 설치/제거를 사용하려면 PSI_AV_AUTO_INSTALL=1로 실행하세요."
            )
        ensure_installed_suite(need_v3=need_v3, need_alyac=need_alyac)
    print(f">>> [{suite_label}] 사전 OS 백신 상태(SecurityCenter2): {get_antivirus_state_map()}")


def try_set_defender(enabled: bool, state_guard=None) -> None:
    """Defender 실시간 보호 전환 시도 (Tamper Protection 차단 시 명확한 사유로 skip)"""
    if state_guard is not None:
        orig_on = find_av_state(DEFENDER_NAME) == "ON"

        def _restore_defender() -> None:
            # 타사 백신이 현재 ON이면 Defender 스누즈 상태가 정상이므로 원복 스킵
            if orig_on and (find_av_state("알약") == "ON" or find_av_state("V3") == "ON"):
                return
            set_defender_realtime(orig_on)

        state_guard.add_restore(
            f"Windows Defender 실시간 보호 원복 ({'ON' if orig_on else 'OFF'})",
            _restore_defender,
        )
    try:
        set_defender_realtime(enabled)
    except DefenderTamperProtectedError as exc:
        pytest.skip(str(exc))
