"""
4. 한글 프로그램 최신 보안 패치 점검 공통 Fixture 및 헬퍼
- prepare_and_cleanup_hwp_package:
  * 테스트 패키지 시작 시 PC에 한글이 설치되어 있으면 자동 제거하여 깨끗한 초기 상태 보장
  * 테스트 패키지 종료 시(실패/중단 포함) 설치된 한글 2024 및 업데이터 창을 모두 정리 원복
- server_session: 가시(Visible) Chrome 기반 관리자 웹(/openDebug, /pcsafeManage) 세션
  * 진입 시 flagCode 134217728 원래 상태 백업, 종료 시 자동 원복
- psi_client: 내PC보안점검 클라이언트 앱 세션 (정책 동기화용 relaunch 및 Invalid handle 복구 지원)
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Optional, Tuple

import pytest
from playwright.sync_api import sync_playwright
from pywinauto import Desktop
import win32gui
import win32process

from common.os_utils import require_admin
from core.app_controller import AppController
from core.desktop_utils import launch_visible_chrome
from pages.client.inspection_result_page import InspectionResultPage
from pages.client.main_page import MainPage
from pages.server.open_debug_page import AdminOpenDebugPage
from pages.server.pcsafe_manage_page import AdminPcsafeManagePage
from tests.security_checks.check_04_한글보안패치.hwp_controller import (
    close_hancom_updater,
    ensure_hwp_not_installed,
    get_hwp2024_version,
    is_hwp_installed,
    uninstall_all_hwp,
)

CHECK_NUM = 4
ITEM_KEYWORD = "한글 프로그램 최신 보안 패치"
AUTO_INSTALL = os.environ.get("PSI_HWP_AUTO_INSTALL", "1") == "1"

# 구 UI 문구와 신규 UI 문구 모두 허용할 수 있도록 핵심 키워드 상수 정의
NOT_INSTALLED_SNIPPETS = ("한컴오피스 한글", "설치되지 않았습니다")
PATCH_REQUIRED_SNIPPETS = ("한컴오피스 한글", "업데이트")
UP_TO_DATE_SNIPPETS = ("한컴오피스 한글", "최신")


@pytest.fixture(scope="package", autouse=True)
def prepare_and_cleanup_hwp_package():
    """
    [패키지 시작] 한글이 이미 설치되어 있으면 먼저 제거하여 초기 미설치 상태 보장.
    [패키지 종료] 테스트 완료/실패/중단 여부와 무관하게 한글 2024 및 업데이터를 모두 제거 원복.
    """
    require_admin("4번 점검(한글 보안 패치) 테스트 실행에는 Windows 관리자 권한이 필요합니다.")

    if AUTO_INSTALL and is_hwp_installed():
        print(
            f">>> [Check04 시작 사전 정리] 기존 한글 설치 감지(버전={get_hwp2024_version()!r}) "
            "-> 제거 후 테스트 진행"
        )
        close_hancom_updater()
        uninstall_all_hwp()
    else:
        print(">>> [Check04 시작 사전 확인] 한글 미설치 상태 확인 완료")

    try:
        yield
    finally:
        try:
            close_hancom_updater()
        except Exception:
            pass
        if AUTO_INSTALL and is_hwp_installed():
            print(
                f">>> [Check04 최종 종료 원복] 잔여 한글 2024 감지(버전={get_hwp2024_version()!r}) "
                "-> 완전 제거 시작"
            )
            try:
                ensure_hwp_not_installed()
                print(">>> [Check04 최종 종료 원복] 한글 2024 제거 완료")
            except Exception as exc:
                print(f">>> [경고] Check04 종료 시 한글 제거 중 오류: {exc}")


@pytest.fixture(scope="package")
def server_session():
    """
    관리자 웹(/openDebug, /pcsafeManage) 가시(Visible) Chrome Playwright 세션.
    패키지 종료 시(예외/중단 포함) /openDebug flagCode 134217728 원래 상태로 반드시 원복합니다.
    """
    proc = launch_visible_chrome(port=9222)
    try:
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
            context = browser.contexts[0]
            page = context.pages[0] if context.pages else context.new_page()

            open_debug_page = AdminOpenDebugPage(page)
            manage_page = AdminPcsafeManagePage(page)
            open_debug_page.login()

            with open_debug_page.preserve_self_update_option() as original_self_update:
                try:
                    yield {
                        "page": page,
                        "open_debug_page": open_debug_page,
                        "manage_page": manage_page,
                        "original_self_update": original_self_update,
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
        ctrl = state.get("ctrl")
        if ctrl is not None:
            try:
                ctrl.close()
            except Exception:
                pass
        time.sleep(1.5)
        try:
            _start()
        except (TimeoutError, RuntimeError):
            time.sleep(2.0)
            _start()

    state["relaunch"] = _relaunch
    _start()
    try:
        yield state
    finally:
        ctrl = state.get("ctrl")
        if ctrl is not None:
            try:
                ctrl.close()
            except Exception:
                pass


def ensure_psi_client_alive(psi_client: Dict[str, Any]) -> None:
    """장시간 설치/패치 중 taKeeper.exe 창 핸들이 무효화된 경우 자동으로 재실행합니다."""
    ctrl = psi_client.get("ctrl")
    hwnd = getattr(ctrl, "hwnd", None) if ctrl is not None else None
    if not hwnd or not win32gui.IsWindow(hwnd):
        print(f">>> [psi_client] 기존 창 핸들({hwnd!r}) 무효 감지 -> 클라이언트 자동 재실행")
        psi_client["relaunch"]()


def set_self_update_option_and_sync(
    server_session: Dict[str, Any],
    psi_client: Dict[str, Any],
    enabled: bool,
    relaunch_client: bool = True,
) -> Tuple[str, str, str]:
    """
    관리자 웹(/openDebug > 배포서버 옵션 관리)의 flagCode 134217728 옵션을 설정하고
    변경이 발생한 경우 클라이언트를 재실행하여 정책을 동기화합니다.
    반환값: (before_color, clicked_color, final_color)
    """
    open_debug_page: AdminOpenDebugPage = server_session["open_debug_page"]
    before_c, clicked_c, final_c = open_debug_page.set_self_update_option(enabled)
    if relaunch_client and before_c != final_c:
        print(
            f">>> [정책 동기화] /openDebug flagCode 134217728 변경({before_c} -> {final_c}) "
            "-> 클라이언트 재실행"
        )
        psi_client["relaunch"]()
    return before_c, clicked_c, final_c


def get_check04_full_detail_text(result_page: InspectionResultPage, timeout: float = 5.0) -> str:
    """
    4번 항목 '상세보기' 모달을 열어 '・진단결과' 본문의 Text 및 ListItem 항목을 모두 수집한 뒤 모달을 닫습니다.
    """
    win = result_page._get_app_window()
    desc = list(win.descendants())
    target_idx = result_page._find_item_Anchor_index(desc, item_name=ITEM_KEYWORD, check_num=CHECK_NUM)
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
                time.sleep(0.35)
                break
        except Exception:
            pass
        time.sleep(0.2)
    return collected_text


def dismiss_psi_modals_and_wait_for_tab(
    psi_client: Dict[str, Any],
    timeout: float = 20.0,
) -> Optional[str]:
    """
    조치(패치 마법사 취소/완료) 직후 PSI 앱 내부에 로딩 오버레이나 알림 모달('확인'/'닫기')이
    사이드바를 가리고 있는 경우 모달을 닫고 활성 탭 이름이 조회될 때까지 대기합니다.
    """
    ensure_psi_client_alive(psi_client)
    result_page: InspectionResultPage = psi_client["result_page"]
    deadline = time.time() + timeout

    while time.time() < deadline:
        try:
            active_tab = result_page.get_active_tab_name()
            if active_tab:
                return active_tab
        except RuntimeError as exc:
            if "Invalid handle" in str(exc):
                print(f">>> [psi_client] 탭 조회 중 핸들 무효 감지({exc}) -> 클라이언트 자동 재실행")
                psi_client["relaunch"]()
                result_page = psi_client["result_page"]
                continue
            raise

        # 사이드바가 가려져 있으면 PSI 내부 모달('확인'/'닫기') 탐색 및 클릭
        try:
            win = result_page._get_app_window()
            btns = [
                ((b.element_info.name or "").strip(), b)
                for b in win.descendants(control_type="Button")
                if (b.element_info.name or "").strip()
            ]
            hit = next(((nm, el) for nm, el in btns if nm in ("확인", "닫기")), None)
            if hit is not None:
                texts = [
                    (t.element_info.name or "").strip()
                    for t in win.descendants(control_type="Text")
                    if (t.element_info.name or "").strip()
                ]
                print(
                    f">>> [psi_client] 잔여 알림 모달 감지 -> '{hit[0]}' 클릭 "
                    f"(요약={' | '.join(texts[-6:])!r})"
                )
                try:
                    hit[1].invoke()
                except Exception:
                    result_page._click_element(hit[1])
                time.sleep(0.5)
                continue
        except Exception:
            pass

        time.sleep(0.4)

    print(">>> [psi_client] 사이드바 활성 탭 복구 시간 초과 -> 클라이언트 재실행으로 복구")
    psi_client["relaunch"]()
    return psi_client["result_page"].get_active_tab_name()


def run_inspection_and_get_check04(
    psi_client: Dict[str, Any],
    use_reinspect: bool = False,
) -> Dict[str, Any]:
    """
    점검(또는 재점검)을 수행하고 4번 항목의 상태, 버튼 정보, 상세 문구, 요약, 전체 행을 반환합니다.
    """
    active_tab = dismiss_psi_modals_and_wait_for_tab(psi_client, timeout=20.0)
    main_page: MainPage = psi_client["main_page"]
    result_page: InspectionResultPage = psi_client["result_page"]

    if use_reinspect and active_tab == "점검결과":
        result_page.click_reinspect(timeout=35.0)
    else:
        if active_tab != "메인":
            main_page.navigate_to_tab("메인")
            main_page.wait_for_main_ready(timeout=15.0)
        main_page.click_start_inspection()
        main_page.wait_for_inspection_and_result_tab(timeout=40.0)
        result_page.navigate_to_results(timeout=15.0)

    stats = result_page.get_summary_stats()
    rows = result_page.get_all_result_rows()
    row4 = next((r for r in rows if int(r["no"]) == CHECK_NUM), None)
    status, btn = result_page.get_item_info(item_name=ITEM_KEYWORD, check_num=CHECK_NUM)
    btn_name = btn.element_info.name if btn else None
    detail_text = get_check04_full_detail_text(result_page)

    has_action_btn = bool(row4["has_action_button"]) if row4 else (btn_name == "조치")
    has_detail_btn = bool(row4["has_detail_button"]) if row4 else (btn_name == "상세보기")

    print(
        f">>> [Check04 결과] 상태={status!r}, 대표버튼={btn_name!r}, "
        f"조치버튼={has_action_btn}, 상세보기={has_detail_btn}, "
        f"요약={stats}, 진단결과={detail_text!r}"
    )

    return {
        "status": status,
        "button_name": btn_name,
        "has_action_button": has_action_btn,
        "has_detail_button": has_detail_btn,
        "detail_text": detail_text,
        "stats": stats,
        "rows": rows,
    }


def click_check04_action_button(psi_client: Dict[str, Any]) -> None:
    """
    점검결과 화면에서 4번 항목의 '조치' 버튼을 클릭합니다.
    (상태 전환 대기는 하지 않고, 후속 팝업/업데이터/패치 마법사는 호출부에서 제어)
    """
    ensure_psi_client_alive(psi_client)
    result_page: InspectionResultPage = psi_client["result_page"]
    result_page.bring_to_front()

    status, btn = result_page.get_item_info(item_name=ITEM_KEYWORD, check_num=CHECK_NUM)
    assert status == "취약", f"4번 항목 '조치' 클릭 전 기대 상태='취약', 실제={status!r}"
    assert btn is not None and btn.element_info.name == "조치", (
        f"4번 항목에서 '조치' 버튼을 찾지 못했습니다 (현재 버튼={btn.element_info.name if btn else None!r})"
    )
    print(f">>> [Check04 조치] 4번 항목 '조치' 버튼 클릭 (rect={btn.rectangle()})")
    try:
        btn.invoke()
    except Exception:
        result_page._click_element(btn)


def handle_psi_agent_install_confirm_modal(
    psi_client: Dict[str, Any],
    confirm: bool,
    timeout: float = 15.0,
) -> str:
    """
    에이전트 패치 설치(flagCode 134217728 = OFF) '조치' 클릭 직후 표시되는
    설치 확인 창(PSI 내부 웹뷰 모달 또는 네이티브 Windows 팝업)을 감지하여
    confirm=True -> '예'/'확인', confirm=False -> '아니오'/'취소' 버튼을 클릭하고 창 본문을 반환합니다.
    """
    ensure_psi_client_alive(psi_client)
    ctrl = psi_client["ctrl"]
    result_page: InspectionResultPage = psi_client["result_page"]
    _, psi_pid = win32process.GetWindowThreadProcessId(ctrl.hwnd)

    target_labels = ("예", "확인", "Yes", "OK") if confirm else ("아니오", "취소", "No", "Cancel")
    opposite_labels = ("아니오", "취소", "No", "Cancel") if confirm else ("예", "확인", "Yes", "OK")
    deadline = time.time() + timeout

    while time.time() < deadline:
        # 1) PSI 내부 WebView UIA 모달 탐색 (예/아니오 또는 확인/취소 버튼 쌍이 동시에 노출된 경우)
        try:
            win = result_page._get_app_window()
            btns = [
                ((b.element_info.name or "").strip(), b)
                for b in win.descendants(control_type="Button")
                if (b.element_info.name or "").strip()
            ]
            has_target = next(((nm, el) for nm, el in btns if nm in target_labels), None)
            has_opposite = next(((nm, el) for nm, el in btns if nm in opposite_labels), None)
            if has_target is not None and has_opposite is not None:
                texts = [
                    (t.element_info.name or "").strip()
                    for t in win.descendants(control_type="Text")
                    if (t.element_info.name or "").strip()
                ]
                modal_summary = " | ".join(texts[-8:])
                print(
                    f">>> [Check04 설치 확인 모달(WebView)] 감지 -> '{has_target[0]}' 클릭 "
                    f"(confirm={confirm}, 요약={modal_summary!r})"
                )
                try:
                    has_target[1].invoke()
                except Exception:
                    result_page._click_element(has_target[1])
                time.sleep(0.6)
                return modal_summary
        except Exception:
            pass

        # 2) 네이티브 Windows 메시지박스(#32770 등, 동일 PID 또는 최상단 대화상자) 탐색
        native_dialogs: List[int] = []

        def _cb(h, _):
            if not win32gui.IsWindowVisible(h) or h == ctrl.hwnd:
                return
            cls = (win32gui.GetClassName(h) or "").strip()
            _, pid = win32process.GetWindowThreadProcessId(h)
            if pid == psi_pid or cls == "#32770":
                title = (win32gui.GetWindowText(h) or "").strip()
                if pid == psi_pid or any(k in title for k in ("보안점검", "한글", "패치", "설치", "알림", "확인")):
                    native_dialogs.append(h)

        win32gui.EnumWindows(_cb, None)
        for dh in native_dialogs:
            try:
                dwin = Desktop(backend="uia").window(handle=dh)
                dbtn_list = [
                    ((b.element_info.name or "").strip(), b)
                    for b in dwin.descendants(control_type="Button")
                    if (b.element_info.name or "").strip()
                ]
                def _norm(s: str) -> str:
                    return s.replace("(&Y)", "").replace("(&N)", "").replace("&", "").strip()

                hit = next(((nm, el) for nm, el in dbtn_list if _norm(nm) in target_labels), None)
                opp = next(((nm, el) for nm, el in dbtn_list if _norm(nm) in opposite_labels), None)
                if hit is not None and opp is not None:
                    dtexts = [
                        (t.element_info.name or "").strip()
                        for t in dwin.descendants(control_type="Text")
                        if (t.element_info.name or "").strip()
                    ]
                    modal_summary = " | ".join(dtexts)
                    print(
                        f">>> [Check04 설치 확인 창(Native)] 감지 -> '{hit[0]}' 클릭 "
                        f"(confirm={confirm}, 본문={modal_summary!r})"
                    )
                    try:
                        hit[1].invoke()
                    except Exception:
                        hit[1].click_input()
                    time.sleep(0.6)
                    return modal_summary
            except Exception:
                continue

        time.sleep(0.25)

    raise TimeoutError(
        f"에이전트 패치 설치 확인 창(예/아니오 또는 확인/취소) 대기 시간 초과({timeout}s)"
    )


def handle_psi_self_update_modal(
    psi_client: Dict[str, Any],
    timeout: float = 15.0,
) -> str:
    """
    자체 업데이트(flagCode 134217728 = ON) '조치' 클릭 직후 PSI 내부 WebView에 표시되는
    모달을 감지하여 처리하고 모달 본문 요약을 반환합니다.
    - 신규 클라이언트: 한컴 업데이터 즉시 실행 후 '확인' 단일 버튼 안내 모달(action-result) 출력 -> '확인' 클릭
    - 구버전 클라이언트: '예'/'아니오' 확인 모달 출력 -> '예'/'확인' 클릭
    """
    ensure_psi_client_alive(psi_client)
    result_page: InspectionResultPage = psi_client["result_page"]

    confirm_labels = ("예", "확인", "Yes", "OK")
    cancel_labels = ("아니오", "취소", "No", "Cancel")
    single_ok_labels = ("확인", "OK")
    deadline = time.time() + timeout

    while time.time() < deadline:
        try:
            win = result_page._get_app_window()
            btns = [
                ((b.element_info.name or "").strip(), b)
                for b in win.descendants(control_type="Button")
                if (b.element_info.name or "").strip()
            ]
            has_confirm = next(((nm, el) for nm, el in btns if nm in confirm_labels), None)
            has_cancel = next(((nm, el) for nm, el in btns if nm in cancel_labels), None)

            # 1) 구버전 호환: 예/아니오(또는 확인/취소) 버튼 쌍이 동시에 노출된 확인 모달
            if has_confirm is not None and has_cancel is not None:
                texts = [
                    (t.element_info.name or "").strip()
                    for t in win.descendants(control_type="Text")
                    if (t.element_info.name or "").strip()
                ]
                modal_summary = " | ".join(texts[-8:])
                print(
                    f">>> [Check04 자체 업데이트 확인 모달(WebView)] 감지 -> '{has_confirm[0]}' 클릭 "
                    f"(요약={modal_summary!r})"
                )
                try:
                    has_confirm[1].invoke()
                except Exception:
                    result_page._click_element(has_confirm[1])
                time.sleep(0.6)
                return modal_summary

            # 2) 신규 클라이언트: 한컴 업데이터 실행 안내 단일 '확인' 버튼 모달(MessageModal)
            single_ok = next(((nm, el) for nm, el in btns if nm in single_ok_labels), None)
            if single_ok is not None and has_cancel is None:
                texts = [
                    (t.element_info.name or "").strip()
                    for t in win.descendants(control_type="Text")
                    if (t.element_info.name or "").strip()
                ]
                modal_summary = " | ".join(texts[-8:])
                btn_cls = (single_ok[1].element_info.class_name or "").lower()
                if (
                    "inspection-detail-confirm" in btn_cls
                    or any(k in modal_summary for k in ("한컴", "업데이트", "업데이터"))
                ):
                    print(
                        f">>> [Check04 자체 업데이트 안내 모달(WebView)] 감지 -> '{single_ok[0]}' 클릭 "
                        f"(요약={modal_summary!r})"
                    )
                    try:
                        single_ok[1].invoke()
                    except Exception:
                        result_page._click_element(single_ok[1])
                    time.sleep(0.6)
                    return modal_summary
        except Exception:
            pass

        time.sleep(0.25)

    raise TimeoutError(
        f"자체 업데이트 안내/확인 모달(확인 또는 예/아니오) 대기 시간 초과({timeout}s)"
    )


def assert_detail_contains(detail_text: str, *expected_snippets: str) -> None:
    """진단결과 상세 문구에 기대 키워드가 모두 포함되어 있는지 대소문자 무시하고 검증합니다."""
    lower_text = (detail_text or "").lower()
    for snippet in expected_snippets:
        assert snippet.lower() in lower_text, (
            f"진단결과 상세 문구에 기대 문자열({snippet!r})이 없습니다.\n실제 문구: {detail_text!r}"
        )
    print(f">>> [진단결과 검증] 상세보기 키워드 포함 확인: {expected_snippets}")


def get_server_policy_score_map(
    server_session: Dict[str, Any],
    psi_client: Dict[str, Any],
) -> Dict[int, int]:
    """관리자 웹(/pcsafeManage)에서 현재 PC 부서 정책의 전체 점검 항목 번호별 배점 맵({no: score}) 조회"""
    ensure_psi_client_alive(psi_client)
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
    assert CHECK_NUM in score_map, f"/pcsafeManage에서 4번 항목 배점을 찾지 못했습니다: {items[:5]}"
    return score_map


def calc_expected_score_delta(
    before_rows: List[Dict[str, Any]],
    after_rows: List[Dict[str, Any]],
    score_map: Dict[int, int],
) -> int:
    """
    두 점검 결과 테이블 스냅샷 간 상태 변화에 따른 서버 배점 기준 기대 점수 변화량을 계산합니다.
    - '안전' -> '취약'/'점검불가': 해당 항목 배점만큼 감점
    - '취약'/'점검불가' -> '안전': 해당 항목 배점만큼 가점
    """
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
