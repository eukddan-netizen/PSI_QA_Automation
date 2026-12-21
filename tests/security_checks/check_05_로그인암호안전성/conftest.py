"""
5. 로그인 암호 안전성 점검 공통 Fixture 및 헬퍼
- prepare_and_cleanup_password_package:
  * 관리자 권한 확인
  * 패키지 종료 시(실패/중단 포함) 반드시 현재 테스트 계정 비밀번호를 기본 암호(47tfhn)로 원복
    및 열려 있는 Windows 설정 창 정리
- server_session: 가시(Visible) Chrome 기반 관리자 웹(/openDebug, /pcsafeManage) 세션
  * 진입 시 5번 항목 관련 /openDebug 배포서버 옵션 4종의 원래 ON/OFF 상태를 백업하고
    종료 시(예외/중단 포함) 반드시 모두 원래 상태로 원복
    - flagCode(col 2) 256: PC보안점검 암호 저장 사용
    - flagCode6(col 7) 1: 보안점검 패스워드 제한 8자리 변경
    - flagCode3(col 4) 1073741824: 보안점검 패스워드검사에서 아이디 포함여부 검사X
    - flagCode3(col 4) 67108864: 보안점검 패스워드 항목 조치 사용자 계정으로 변경
- psi_client: 내PC보안점검 클라이언트 앱 세션 (정책 동기화용 relaunch 및 Invalid handle 복구 지원)
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Tuple

import pytest
from playwright.sync_api import sync_playwright
import win32gui

from common.os_utils import require_admin
from core.app_controller import AppController
from core.desktop_utils import launch_visible_chrome
from pages.client.inspection_result_page import InspectionResultPage
from pages.client.main_page import MainPage
from pages.client.modals.password_change_modal_page import PasswordChangeModalPage
from pages.client.modals.windows_password_modal import (
    click_windows_password_skip,
    is_windows_password_modal_open,
    submit_windows_password,
)
from pages.server.open_debug_page import AdminOpenDebugPage
from pages.server.pcsafe_manage_page import AdminPcsafeManagePage
from tests.security_checks.check_05_로그인암호안전성.password_controller import (
    DEFAULT_TEST_PASSWORD,
    close_windows_settings,
    ensure_default_password,
    set_windows_password,
)

CHECK_NUM = 5
ITEM_KEYWORD = "로그인 암호 안전성"

# 개발자 최신 명세 및 현재 클라이언트 빌드 실측 문구 상수 (양쪽 빌드 호환)
MSG_SKIPPED = "사용자의 건너뛰기 요청으로 점검을 하지 않았습니다."
MSG_NOT_SET = "암호가 설정되어 있지 않습니다."
CONTAINS_USERNAME_VARIANTS = (
    "암호에 사용자 이름이 들어 있습니다.",
    "암호에 사용자명이 들어있습니다.",
)
STRONG_VARIANTS = (
    "현재 안전한 암호를 사용하고 있습니다.",
    "현재 강력한 암호를 사용하고 있습니다.",
)
TOO_SHORT_9_SNIPPETS = ("암호의 길이가 너무 짧습니다.", "9자")
TOO_SHORT_8_SNIPPETS = ("암호의 길이가 너무 짧습니다.",)
INSUFFICIENT_9_SNIPPETS = ("문자 조합이 부족합니다.", "9자")
INSUFFICIENT_8_SNIPPETS = ("문자 조합이 부족합니다.",)

# 5번 점검 관련 /openDebug 배포서버 옵션 4종 목록
CHECK05_DEPLOY_OPTIONS: List[Tuple[str, int, str]] = [
    (
        AdminOpenDebugPage.FLAG_SAVE_PASSWORD_CODE,
        AdminOpenDebugPage.FLAG_SAVE_PASSWORD_COL_IDX,
        "암호 저장 사용(flagCode:256)",
    ),
    (
        AdminOpenDebugPage.FLAG_PW_MIN_LEN_8_CODE,
        AdminOpenDebugPage.FLAG_PW_MIN_LEN_8_COL_IDX,
        "패스워드 제한 8자리 변경(flagCode6:1)",
    ),
    (
        AdminOpenDebugPage.FLAG_PW_SKIP_USERNAME_CODE,
        AdminOpenDebugPage.FLAG_PW_SKIP_USERNAME_COL_IDX,
        "아이디 포함여부 검사X(flagCode3:1073741824)",
    ),
    (
        AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_CODE,
        AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_COL_IDX,
        "조치 사용자 계정(Windows 로그인 옵션) 변경(flagCode3:67108864)",
    ),
]


@pytest.fixture(scope="package", autouse=True)
def prepare_and_cleanup_password_package():
    """
    [패키지 시작] 관리자 권한 검증 및 기본 테스트 암호(47tfhn) 초기 정렬.
    [패키지 종료] 성공/실패/중단 여부와 무관하게 반드시 비밀번호를 47tfhn으로 원복하고
    열려 있는 Windows 설정 창을 정리합니다.
    """
    require_admin("5번 점검(로그인 암호 안전성) 테스트 실행에는 Windows 관리자 권한이 필요합니다.")
    close_windows_settings()
    ensure_default_password()
    try:
        yield
    finally:
        try:
            close_windows_settings()
        except Exception:
            pass
        try:
            print(">>> [Check05 최종 종료 원복] Windows 계정 비밀번호를 기본값(47tfhn)으로 원복합니다.")
            ensure_default_password()
        except Exception as exc:
            print(f">>> [경고] Check05 종료 시 비밀번호 원복 중 오류: {exc}")


@pytest.fixture(scope="package")
def server_session():
    """
    관리자 웹(/openDebug, /pcsafeManage) 가시(Visible) Chrome Playwright 세션.
    패키지 종료 시(예외/중단 포함) 5번 점검 관련 /openDebug 옵션 4종을 모두 원래 상태로 원복합니다.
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

            with open_debug_page.preserve_deploy_options(CHECK05_DEPLOY_OPTIONS) as original_options:
                try:
                    yield {
                        "page": page,
                        "open_debug_page": open_debug_page,
                        "manage_page": manage_page,
                        "original_options": original_options,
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
    """taKeeper.exe 창 핸들이 무효화된 경우 자동으로 재실행합니다."""
    ctrl = psi_client.get("ctrl")
    hwnd = getattr(ctrl, "hwnd", None) if ctrl is not None else None
    if not hwnd or not win32gui.IsWindow(hwnd):
        print(f">>> [psi_client] 기존 창 핸들({hwnd!r}) 무효 감지 -> 클라이언트 자동 재실행")
        psi_client["relaunch"]()


def set_deploy_option_and_sync(
    server_session: Dict[str, Any],
    psi_client: Dict[str, Any],
    code: str,
    col_idx: int,
    enabled: bool,
    relaunch_client: bool = True,
) -> Tuple[str, str, str]:
    """
    /openDebug 배포서버 옵션을 설정하고 상태 변경이 발생한 경우 클라이언트를 재실행해 정책을 동기화합니다.
    반환값: (before_color, clicked_color, final_color)
    """
    open_debug_page: AdminOpenDebugPage = server_session["open_debug_page"]
    before_c, clicked_c, final_c = open_debug_page.set_deploy_option(code, col_idx, enabled)
    if relaunch_client and before_c != final_c:
        print(
            f">>> [정책 동기화] /openDebug (col={col_idx}, code={code}) 변경({before_c} -> {final_c}) "
            "-> 서버/에이전트 반영 대기(2.5s) 후 클라이언트 재실행"
        )
        time.sleep(2.5)
        psi_client["relaunch"]()
    return before_c, clicked_c, final_c


def ensure_base_server_policy(
    server_session: Dict[str, Any],
    psi_client: Dict[str, Any],
    save_password: bool = False,
    min_len_8: bool = False,
    skip_username: bool = False,
    win_login_action: bool = False,
) -> None:
    """
    5번 점검 관련 /openDebug 옵션 4종을 원하는 조합으로 일괄 정렬하고,
    1개라도 변경된 경우 클라이언트를 1회 재실행하여 정책을 동기화합니다.
    """
    open_debug_page: AdminOpenDebugPage = server_session["open_debug_page"]
    targets = [
        (AdminOpenDebugPage.FLAG_SAVE_PASSWORD_CODE, AdminOpenDebugPage.FLAG_SAVE_PASSWORD_COL_IDX, save_password),
        (AdminOpenDebugPage.FLAG_PW_MIN_LEN_8_CODE, AdminOpenDebugPage.FLAG_PW_MIN_LEN_8_COL_IDX, min_len_8),
        (AdminOpenDebugPage.FLAG_PW_SKIP_USERNAME_CODE, AdminOpenDebugPage.FLAG_PW_SKIP_USERNAME_COL_IDX, skip_username),
        (AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_CODE, AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_COL_IDX, win_login_action),
    ]
    changed = False
    for code, col_idx, target_on in targets:
        before_c, _, final_c = open_debug_page.set_deploy_option(code, col_idx, target_on)
        if before_c != final_c:
            changed = True
    if changed:
        print(">>> [정책 동기화] /openDebug 옵션 변경 반영을 위해 클라이언트 재실행")
        psi_client["relaunch"]()


def dismiss_open_modals_if_any(psi_client: Dict[str, Any]) -> None:
    """암호 입력/변경 모달 또는 알림 모달이 남아 있는 경우 정리하고 사이드바 활성 상태를 복구합니다."""
    ensure_psi_client_alive(psi_client)
    ctrl = psi_client["ctrl"]
    result_page: InspectionResultPage = psi_client["result_page"]

    if is_windows_password_modal_open(ctrl.hwnd):
        print(">>> [Check05 정리] 잔여 윈도우 로그인 암호 입력 모달 감지 -> '건너뛰기'로 닫기")
        click_windows_password_skip(ctrl.hwnd)
        time.sleep(0.5)

    pw_change = PasswordChangeModalPage(ctrl.hwnd)
    if pw_change.is_open():
        pw_change.click_cancel()
        time.sleep(0.3)
    pw_change.dismiss_completion_alert_if_present(timeout=0.5)

    # 사이드바가 모달에 가려 활성 탭이 안 보이면 일반 취소/닫기/아니오 버튼 정리 후 필요 시 재실행
    if result_page.get_active_tab_name() is None:
        try:
            win = result_page._get_app_window()
            for b in win.descendants(control_type="Button"):
                nm = (b.element_info.name or "").strip()
                if nm in ("취소", "아니오", "닫기", "건너뛰기", "확인"):
                    print(f">>> [Check05 정리] 잔여 모달 버튼 '{nm}' 클릭")
                    try:
                        b.invoke()
                    except Exception:
                        result_page._click_element(b)
                    time.sleep(0.5)
                    break
        except Exception:
            pass
    if result_page.get_active_tab_name() is None:
        print(">>> [Check05 정리] 사이드바 활성 탭 미감지 -> 클라이언트 재실행으로 복구")
        psi_client["relaunch"]()


def click_start_or_reinspect_raw(
    psi_client: Dict[str, Any],
    use_reinspect: bool = False,
) -> None:
    """
    자동 암호 모달 처리 없이 순수하게 '▶ 점검 시작' 또는 '재점검' 버튼만 클릭합니다.
    이후 모달 제어(오입력, 건너뛰기, 빈 암호, 지정 암호 입력)는 호출부에서 직접 수행합니다.
    """
    ensure_psi_client_alive(psi_client)
    dismiss_open_modals_if_any(psi_client)
    main_page: MainPage = psi_client["main_page"]
    result_page: InspectionResultPage = psi_client["result_page"]
    main_page.bring_to_front()

    active_tab = result_page.get_active_tab_name()
    if use_reinspect and active_tab == "점검결과":
        win = result_page._get_app_window()
        for btn in win.descendants(control_type="Button"):
            if "재점검" in (btn.element_info.name or ""):
                print(">>> [Check05] '재점검' 버튼 클릭 (raw)")
                result_page._click_element(btn)
                return
        raise RuntimeError("점검결과 화면에서 '재점검' 버튼을 찾지 못했습니다.")

    if active_tab != "메인":
        main_page.navigate_to_tab("메인")
        main_page.wait_for_main_ready(timeout=15.0)

    target_h, win = main_page._connect_window()
    for btn in win.descendants(control_type="Button"):
        nm = btn.element_info.name or ""
        if "점검 시작" in nm or "점검시작" in nm:
            print(">>> [Check05] '▶ 점검 시작' 버튼 클릭 (raw)")
            main_page._click_element(btn, target_h)
            return
    raise RuntimeError("메인 화면에서 '▶ 점검 시작' 버튼을 찾지 못했습니다.")


def collect_check05_result(psi_client: Dict[str, Any]) -> Dict[str, Any]:
    """현재 '점검결과' 탭에서 5번 항목의 상태, 버튼, 진단결과 상세 문구, 상단 요약, 전체 행을 수집합니다."""
    ensure_psi_client_alive(psi_client)
    result_page: InspectionResultPage = psi_client["result_page"]
    result_page.wait_for_result_ready(timeout=15.0)

    stats = result_page.get_summary_stats()
    rows = result_page.get_all_result_rows()
    row5 = next((r for r in rows if int(r["no"]) == CHECK_NUM), None)
    status, btn = result_page.get_item_info(item_name=ITEM_KEYWORD, check_num=CHECK_NUM)
    btn_name = btn.element_info.name if btn else None
    detail_text = result_page.get_item_detail_description(check_num=CHECK_NUM, timeout=5.0) or ""

    has_action_btn = bool(row5["has_action_button"]) if row5 else (btn_name == "조치")
    has_detail_btn = bool(row5["has_detail_button"]) if row5 else (btn_name == "상세보기")

    print(
        f">>> [Check05 결과] 상태={status!r}, 대표버튼={btn_name!r}, "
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


def run_inspection_and_get_check05(
    psi_client: Dict[str, Any],
    password: Optional[str] = None,
    use_reinspect: bool = False,
    skip_modal: bool = False,
    timeout: float = 40.0,
) -> Dict[str, Any]:
    """
    점검(또는 재점검)을 실행하고 암호 입력 모달을 지정된 방식(password 입력 또는 건너뛰기)으로 처리한 뒤
    '점검결과' 탭에서 5번 항목 결과를 반환합니다.
    반환 딕셔너리에는 `modal_appeared`(bool)가 함께 포함됩니다.
    """
    ensure_psi_client_alive(psi_client)
    ctrl = psi_client["ctrl"]
    result_page: InspectionResultPage = psi_client["result_page"]

    # 재점검 시 이전 결과 화면과 구분하기 위해 시작 전 최근점검일시 기록
    prev_tab = result_page.get_active_tab_name()
    prev_time = ""
    if use_reinspect and prev_tab == "점검결과":
        try:
            prev_time = result_page.get_user_info().get("last_inspection_time", "")
        except Exception:
            prev_time = ""

    click_start_or_reinspect_raw(psi_client, use_reinspect=use_reinspect)

    modal_appeared = False
    modal_handled = False
    saw_inspection_tab = False
    time_changed = False
    pwd_to_use = DEFAULT_TEST_PASSWORD if password is None else password
    start_ts = time.time()
    deadline = start_ts + timeout

    while time.time() < deadline:
        if is_windows_password_modal_open(ctrl.hwnd):
            modal_appeared = True
            if not modal_handled:
                if skip_modal:
                    click_windows_password_skip(ctrl.hwnd)
                else:
                    submit_windows_password(ctrl.hwnd, pwd_to_use)
                modal_handled = True
                time.sleep(0.5)
                continue

        active = result_page.get_active_tab_name()
        if active == "점검":
            saw_inspection_tab = True
        elif active == "점검결과":
            if not use_reinspect or prev_tab != "점검결과":
                # 메인에서 시작한 경우: 점검결과 도달
                if saw_inspection_tab or modal_handled or (time.time() - start_ts > 2.5):
                    time.sleep(0.8)
                    break
            else:
                # 점검결과 탭에서 재점검한 경우: 점검 탭을 거쳤거나, 모달 처리했거나, 최근점검일시가 갱신됨
                cur_time = ""
                try:
                    cur_time = result_page.get_user_info().get("last_inspection_time", "")
                except Exception:
                    pass
                time_changed = bool(prev_time and cur_time and cur_time != prev_time)
                if (
                    saw_inspection_tab
                    or modal_handled
                    or time_changed
                    or (time.time() - start_ts > 5.0)
                ):
                    if not (saw_inspection_tab or modal_handled or time_changed):
                        print(
                            f">>> [Check05 경고] 재점검 후 점검 전환/모달/일시갱신 미감지 상태로 5초 경과 "
                            f"(prev_time={prev_time!r}, cur_time={cur_time!r})"
                        )
                    time.sleep(0.8)
                    break
        time.sleep(0.2)
    else:
        raise TimeoutError(
            f"5번 점검 완료 및 '점검결과' 탭 도달 시간 초과({timeout}s, "
            f"modal_appeared={modal_appeared}, saw_inspection={saw_inspection_tab})"
        )

    res = collect_check05_result(psi_client)
    res["modal_appeared"] = modal_appeared
    res["inspection_ran"] = bool(saw_inspection_tab or modal_handled or time_changed)
    return res


def click_check05_action_button(
    psi_client: Dict[str, Any],
    expected_status: Optional[str] = "취약",
) -> None:
    """점검결과 화면에서 5번 항목의 '조치' 버튼을 클릭합니다."""
    ensure_psi_client_alive(psi_client)
    result_page: InspectionResultPage = psi_client["result_page"]
    result_page.bring_to_front()

    status, btn = result_page.get_item_info(item_name=ITEM_KEYWORD, check_num=CHECK_NUM)
    if expected_status is not None:
        assert status == expected_status, (
            f"5번 항목 '조치' 클릭 전 기대 상태={expected_status!r}, 실제={status!r}"
        )
    assert btn is not None and btn.element_info.name == "조치", (
        f"5번 항목에서 '조치' 버튼을 찾지 못했습니다 (현재 버튼={btn.element_info.name if btn else None!r})"
    )
    print(f">>> [Check05 조치] 5번 항목 '조치' 버튼 클릭 (현재상태={status!r}, rect={btn.rectangle()})")
    try:
        btn.invoke()
    except Exception:
        result_page._click_element(btn)


def assert_detail_contains(detail_text: str, *expected_snippets: str) -> None:
    """진단결과 상세 문구에 기대 문자열이 모두 포함되어 있는지 검증합니다."""
    for snippet in expected_snippets:
        assert snippet in (detail_text or ""), (
            f"진단결과 상세 문구에 기대 문자열({snippet!r})이 없습니다.\n실제 문구: {detail_text!r}"
        )
    print(f">>> [진단결과 검증] 포함 확인: {expected_snippets}")


def assert_detail_matches_any(detail_text: str, accepted_variants: Tuple[str, ...]) -> None:
    """진단결과 상세 문구가 허용 문구 후보 중 하나 이상을 포함하는지 검증합니다."""
    txt = detail_text or ""
    assert any(v in txt for v in accepted_variants), (
        f"진단결과 상세 문구가 기대 후보({accepted_variants})와 일치하지 않습니다.\n실제 문구: {detail_text!r}"
    )
    print(f">>> [진단결과 검증] 일치 확인: {detail_text!r}")


def handle_win_login_confirm_modal(
    psi_client: Dict[str, Any],
    timeout: float = 10.0,
) -> Tuple[str, str]:
    """
    flagCode3:67108864 ON 상태에서 5번 '조치' 클릭 후 노출되는 모달을 판별/처리합니다.
    반환값: (status, message)
      - ('win_login_modal', modal_msg): '설정 > 계정 > 로그인 옵션' 안내 모달 감지 및 '예'/'확인' 클릭 완료
      - ('product_change_modal', title): 정책 동기화 지연으로 구 정책('윈도우 계정 암호 변경' 창)이 대신 열린 경우
    """
    ensure_psi_client_alive(psi_client)
    ctrl = psi_client["ctrl"]
    result_page: InspectionResultPage = psi_client["result_page"]
    pw_modal = PasswordChangeModalPage(ctrl.hwnd)
    deadline = time.time() + timeout
    last_texts: List[str] = []

    while time.time() < deadline:
        try:
            win = result_page._get_app_window()
            texts = [
                (t.element_info.name or "").strip()
                for t in win.descendants(control_type="Text")
                if (t.element_info.name or "").strip()
            ]
            last_texts = texts
            hit_texts = [
                t
                for t in texts
                if any(
                    kw in t
                    for kw in (
                        "로그인 옵션",
                        "로그인 설정",
                        "암호를 변경한 후",
                        "설정에서 암호를 변경",
                    )
                )
            ]
            if hit_texts:
                modal_msg = " | ".join(hit_texts)
                for b in win.descendants(control_type="Button"):
                    nm = (b.element_info.name or "").strip()
                    if nm in ("예", "확인", "닫기", "Yes", "OK"):
                        print(f">>> [Check05 로그인옵션 안내 모달] 감지 -> '{nm}' 클릭 ({modal_msg!r})")
                        try:
                            b.invoke()
                        except Exception:
                            result_page._click_element(b)
                        time.sleep(0.5)
                        return "win_login_modal", modal_msg
                # 버튼이 아직 렌더링 중이거나 자동 닫힘 토스트/알림인 경우 설정 창이 이미 열렸다면 통과
                from tests.security_checks.check_05_로그인암호안전성.password_controller import (
                    is_windows_settings_open,
                )
                if is_windows_settings_open():
                    print(f">>> [Check05 로그인옵션 안내] Windows 설정 창 이미 오픈 감지 ({modal_msg!r})")
                    return "win_login_modal", modal_msg

            # 정책 동기화 지연으로 제품 암호 변경 창('윈도우 계정 암호 변경')이 열린 경우 즉시 감지 반환
            if pw_modal.is_open():
                print(
                    ">>> [Check05 로그인옵션 안내 모달] 정책 동기화 지연 감지: "
                    "'윈도우 계정 암호 변경' 모달이 대신 열렸습니다."
                )
                return "product_change_modal", PasswordChangeModalPage.MODAL_TITLE
        except Exception:
            pass
        time.sleep(0.2)

    raise TimeoutError(
        f"Windows 로그인 옵션 안내 모달 대기 시간 초과({timeout}s, 최근 텍스트={last_texts[-8:]!r})"
    )


def get_server_policy_score_map(
    server_session: Dict[str, Any],
    psi_client: Dict[str, Any],
) -> Dict[int, int]:
    """관리자 웹(/pcsafeManage)에서 현재 PC 부서 정책의 점검 항목별 배점 맵({no: score}) 조회"""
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
    assert CHECK_NUM in score_map, f"/pcsafeManage에서 5번 항목 배점을 찾지 못했습니다: {items[:6]}"
    return score_map


def calc_expected_score_delta(
    before_rows: List[Dict[str, Any]],
    after_rows: List[Dict[str, Any]],
    score_map: Dict[int, int],
) -> int:
    """두 점검 결과 스냅샷 간 상태 변화에 따른 서버 배점 기준 기대 점수 변화량 계산"""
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


def reset_to_vulnerable_default_and_inspect(
    psi_client: Dict[str, Any],
    use_reinspect: bool = True,
) -> Dict[str, Any]:
    """
    안전 상태로 전환된 뒤 후속 취약 기반 조치 테스트 진입을 위해
    계정 비밀번호를 기본 취약 암호(47tfhn)로 재변경하고 재점검하여 취약 상태('조치' 버튼 노출)를 재현합니다.
    """
    set_windows_password(DEFAULT_TEST_PASSWORD)
    res = run_inspection_and_get_check05(
        psi_client,
        password=DEFAULT_TEST_PASSWORD,
        use_reinspect=use_reinspect,
    )
    assert res["status"] == "취약" and res["has_action_button"], (
        f"취약 상태(47tfhn) 재현 실패: status={res['status']!r}, has_action={res['has_action_button']}"
    )
    return res
