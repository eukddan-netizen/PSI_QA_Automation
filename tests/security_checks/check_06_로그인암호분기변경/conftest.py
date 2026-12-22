"""
6. 로그인 암호 분기별 변경 여부 점검 공통 Fixture 및 헬퍼
- prepare_and_cleanup_check06_package:
  * 관리자 권한 확인
  * 패키지 종료 시(실패/중단 포함) 반드시 Windows 시간 동기화(w32time), 현재 테스트 계정 비밀번호(47tfhn) 및
    PasswordLastSet(0일 경과)을 원복하고 열려 있는 Windows 설정 창을 정리
- server_session: 가시(Visible) Chrome 기반 관리자 웹(/openDebug, /pcsafeManage) 세션
  * 진입 시 6번 항목 관련 /openDebug 배포서버 옵션 3종의 원래 ON/OFF 상태를 백업하고
    종료 시(예외/중단 포함) 반드시 모두 원래 상태로 원복
    - flagCode5(col 6) 8388608: 보안점검 패스워드 변경주기 반기로 변경 (OFF=90일, ON=180일)
    - flagCode(col 2) 256: PC보안점검 암호 저장 사용
    - flagCode3(col 4) 67108864: 보안점검 패스워드 항목 조치 사용자 계정으로 변경 (Windows 로그인 옵션)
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
    get_windows_password_modal_error,
    is_windows_password_modal_open,
    submit_windows_password,
)
from pages.server.open_debug_page import AdminOpenDebugPage
from pages.server.pcsafe_manage_page import AdminPcsafeManagePage
from tests.security_checks.check_06_로그인암호분기변경.password_age_controller import (
    DEFAULT_TEST_PASSWORD,
    close_windows_settings,
    is_windows_settings_open,
    reset_password_and_age_to_default,
)

CHECK_NUM = 6
ITEM_KEYWORD = "로그인 암호 분기별 변경"

CHECK05_NUM = 5
CHECK05_KEYWORD = "로그인 암호 안전성"

# 공백 제거 비교용 진단결과 기대 문구 (클라이언트 빌드별 띄어쓰기 '변경한지' vs '변경한 지' 모두 호환)
MSG_90_SAFE_COMPACT = "암호를변경한지3개월이되지않았습니다"
MSG_90_VULN_COMPACT = "암호를변경한지3개월이넘었습니다"
MSG_180_SAFE_COMPACT = "암호를변경한지6개월이되지않았습니다"
MSG_180_VULN_COMPACT = "암호를변경한지6개월이넘었습니다"
MSG_CHECK05_SKIPPED = "사용자의 건너뛰기 요청으로 점검을 하지 않았습니다."

# 6번 점검 관련 /openDebug 배포서버 옵션 3종 목록
CHECK06_DEPLOY_OPTIONS: List[Tuple[str, int, str]] = [
    (
        AdminOpenDebugPage.FLAG_PW_CYCLE_HALF_YEAR_CODE,
        AdminOpenDebugPage.FLAG_PW_CYCLE_HALF_YEAR_COL_IDX,
        "패스워드 변경주기 반기로 변경(flagCode5:8388608)",
    ),
    (
        AdminOpenDebugPage.FLAG_SAVE_PASSWORD_CODE,
        AdminOpenDebugPage.FLAG_SAVE_PASSWORD_COL_IDX,
        "암호 저장 사용(flagCode:256)",
    ),
    (
        AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_CODE,
        AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_COL_IDX,
        "조치 사용자 계정(Windows 로그인 옵션) 변경(flagCode3:67108864)",
    ),
]


def compact_text(text: str) -> str:
    """띄어쓰기 차이에 무관하게 비교하기 위해 공백/개행을 제거합니다."""
    return "".join((text or "").split())


def assert_detail_compact_contains(detail_text: str, *expected_compact_snippets: str) -> None:
    """진단결과 상세 문구(공백 제거)에 기대 문자열이 모두 포함되어 있는지 검증합니다."""
    norm = compact_text(detail_text)
    for snippet in expected_compact_snippets:
        expected_norm = compact_text(snippet)
        assert expected_norm in norm, (
            f"진단결과 상세 문구에 기대 문자열({snippet!r})이 없습니다.\n실제 문구: {detail_text!r}"
        )
    print(f">>> [Check06 진단결과 검증] 포함 확인: {expected_compact_snippets} (실제={detail_text!r})")


@pytest.fixture(scope="package", autouse=True)
def prepare_and_cleanup_check06_package():
    """
    [패키지 시작] 관리자 권한 검증 및 기본 테스트 암호(47tfhn, 0일 경과) 초기 정렬.
    [패키지 종료] 성공/실패/중단 여부와 무관하게 반드시 Windows 시각·w32time,
    비밀번호(47tfhn, 0일 경과)를 원복하고 열려 있는 Windows 설정 창을 정리합니다.
    """
    require_admin("6번 점검(로그인 암호 분기별 변경) 테스트 실행에는 Windows 관리자 권한이 필요합니다.")
    close_windows_settings()
    reset_password_and_age_to_default()
    try:
        yield
    finally:
        try:
            close_windows_settings()
        except Exception:
            pass
        try:
            print(">>> [Check06 최종 종료 원복] Windows 시간 동기화 및 기본 암호(47tfhn, 0일)로 원복합니다.")
            reset_password_and_age_to_default()
        except Exception as exc:
            print(f">>> [경고] Check06 종료 시 원복 중 오류: {exc}")


@pytest.fixture(scope="package")
def server_session():
    """
    관리자 웹(/openDebug, /pcsafeManage) 가시(Visible) Chrome Playwright 세션.
    패키지 종료 시(예외/중단 포함) 6번 점검 관련 /openDebug 옵션 3종을 모두 원래 상태로 원복합니다.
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

            with open_debug_page.preserve_deploy_options(CHECK06_DEPLOY_OPTIONS) as original_options:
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
            f">>> [Check06 정책 동기화] /openDebug (col={col_idx}, code={code}) 변경({before_c} -> {final_c}) "
            "-> 서버/에이전트 반영 대기(2.5s) 후 클라이언트 재실행"
        )
        time.sleep(2.5)
        psi_client["relaunch"]()
    return before_c, clicked_c, final_c


def ensure_base_server_policy(
    server_session: Dict[str, Any],
    psi_client: Dict[str, Any],
    half_year_cycle: bool = False,
    save_password: bool = False,
    win_login_action: bool = False,
) -> None:
    """
    6번 점검 관련 /openDebug 옵션 3종을 원하는 조합으로 일괄 정렬하고,
    1개라도 변경된 경우 클라이언트를 1회 재실행하여 정책을 동기화합니다.
    """
    open_debug_page: AdminOpenDebugPage = server_session["open_debug_page"]
    targets = [
        (
            AdminOpenDebugPage.FLAG_PW_CYCLE_HALF_YEAR_CODE,
            AdminOpenDebugPage.FLAG_PW_CYCLE_HALF_YEAR_COL_IDX,
            half_year_cycle,
        ),
        (
            AdminOpenDebugPage.FLAG_SAVE_PASSWORD_CODE,
            AdminOpenDebugPage.FLAG_SAVE_PASSWORD_COL_IDX,
            save_password,
        ),
        (
            AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_CODE,
            AdminOpenDebugPage.FLAG_PW_WIN_LOGIN_ACTION_COL_IDX,
            win_login_action,
        ),
    ]
    changed = False
    for code, col_idx, target_on in targets:
        before_c, _, final_c = open_debug_page.set_deploy_option(code, col_idx, target_on)
        if before_c != final_c:
            changed = True
    if changed:
        print(">>> [Check06 정책 동기화] /openDebug 옵션 변경 반영 대기(2.5s) 후 클라이언트 재실행")
        time.sleep(2.5)
        psi_client["relaunch"]()


def dismiss_open_modals_if_any(psi_client: Dict[str, Any]) -> None:
    """암호 입력/변경 모달 또는 알림 모달이 남아 있는 경우 정리하고 사이드바 활성 상태를 복구합니다."""
    ensure_psi_client_alive(psi_client)
    ctrl = psi_client["ctrl"]
    result_page: InspectionResultPage = psi_client["result_page"]

    if is_windows_password_modal_open(ctrl.hwnd):
        print(">>> [Check06 정리] 잔여 윈도우 로그인 암호 입력 모달 감지 -> '건너뛰기'로 닫기")
        click_windows_password_skip(ctrl.hwnd)
        time.sleep(0.5)

    pw_change = PasswordChangeModalPage(ctrl.hwnd)
    if pw_change.is_open():
        pw_change.click_cancel()
        time.sleep(0.3)
    pw_change.dismiss_completion_alert_if_present(timeout=0.5)

    if result_page.get_active_tab_name() is None:
        try:
            win = result_page._get_app_window()
            for b in win.descendants(control_type="Button"):
                nm = (b.element_info.name or "").strip()
                if nm in ("취소", "아니오", "닫기", "건너뛰기", "확인"):
                    print(f">>> [Check06 정리] 잔여 모달 버튼 '{nm}' 클릭")
                    try:
                        b.invoke()
                    except Exception:
                        result_page._click_element(b)
                    time.sleep(0.5)
                    break
        except Exception:
            pass
    if result_page.get_active_tab_name() is None:
        print(">>> [Check06 정리] 사이드바 활성 탭 미감지 -> 클라이언트 재실행으로 복구")
        psi_client["relaunch"]()


def click_start_or_reinspect_raw(
    psi_client: Dict[str, Any],
    use_reinspect: bool = False,
) -> None:
    """자동 암호 모달 처리 없이 순수하게 '▶ 점검 시작' 또는 '재점검' 버튼만 클릭합니다."""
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
                print(">>> [Check06] '재점검' 버튼 클릭 (raw)")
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
            print(">>> [Check06] '▶ 점검 시작' 버튼 클릭 (raw)")
            main_page._click_element(btn, target_h)
            return
    raise RuntimeError("메인 화면에서 '▶ 점검 시작' 버튼을 찾지 못했습니다.")


def collect_check06_result(
    psi_client: Dict[str, Any],
    include_check05_detail: bool = False,
) -> Dict[str, Any]:
    """현재 '점검결과' 탭에서 6번(및 5번 요약) 항목의 상태, 버튼, 진단결과 상세 문구, 상단 요약, 전체 행을 수집합니다."""
    ensure_psi_client_alive(psi_client)
    result_page: InspectionResultPage = psi_client["result_page"]
    result_page.wait_for_result_ready(timeout=15.0)

    stats = result_page.get_summary_stats()
    rows = result_page.get_all_result_rows()
    row6 = next((r for r in rows if int(r["no"]) == CHECK_NUM), None)
    row5 = next((r for r in rows if int(r["no"]) == CHECK05_NUM), None)

    status, btn = result_page.get_item_info(item_name=ITEM_KEYWORD, check_num=CHECK_NUM)
    btn_name = btn.element_info.name if btn else None
    detail_text = result_page.get_item_detail_description(check_num=CHECK_NUM, timeout=5.0) or ""

    has_action_btn = bool(row6["has_action_button"]) if row6 else (btn_name == "조치")
    has_detail_btn = bool(row6["has_detail_button"]) if row6 else (btn_name == "상세보기")

    check05_status = row5["status"] if row5 else None
    check05_detail = ""
    if include_check05_detail:
        check05_detail = result_page.get_item_detail_description(check_num=CHECK05_NUM, timeout=5.0) or ""

    print(
        f">>> [Check06 결과] 6번={status!r}(버튼={btn_name!r}, 조치={has_action_btn}, 상세={has_detail_btn}), "
        f"5번={check05_status!r}, 요약={stats}, 진단결과={detail_text!r}"
    )
    return {
        "status": status,
        "button_name": btn_name,
        "has_action_button": has_action_btn,
        "has_detail_button": has_detail_btn,
        "detail_text": detail_text,
        "check05_status": check05_status,
        "check05_detail_text": check05_detail,
        "stats": stats,
        "rows": rows,
    }


def run_inspection_and_get_check06(
    psi_client: Dict[str, Any],
    password: Optional[str] = None,
    use_reinspect: bool = False,
    skip_modal: bool = False,
    include_check05_detail: bool = False,
    timeout: float = 40.0,
) -> Dict[str, Any]:
    """
    점검(또는 재점검)을 실행하고 암호 입력 모달을 지정된 방식(password 입력 또는 건너뛰기)으로 처리한 뒤
    '점검결과' 탭에서 6번 항목 결과를 반환합니다.
    재점검 클릭이 미감지된 경우 메인 탭 '▶ 점검 시작'으로 1회 자동 재시도합니다.
    """
    ensure_psi_client_alive(psi_client)
    ctrl = psi_client["ctrl"]
    result_page: InspectionResultPage = psi_client["result_page"]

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
                if saw_inspection_tab or modal_handled or (time.time() - start_ts > 2.5):
                    time.sleep(0.8)
                    break
            else:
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
                    time.sleep(0.8)
                    break
        time.sleep(0.2)
    else:
        raise TimeoutError(
            f"6번 점검 완료 및 '점검결과' 탭 도달 시간 초과({timeout}s, "
            f"modal_appeared={modal_appeared}, saw_inspection={saw_inspection_tab})"
        )

    inspection_ran = bool(saw_inspection_tab or modal_handled or time_changed)
    if use_reinspect and not inspection_ran:
        print(">>> [Check06] 재점검 미감지 -> 메인 탭 '▶ 점검 시작'으로 1회 재시도")
        return run_inspection_and_get_check06(
            psi_client,
            password=password,
            use_reinspect=False,
            skip_modal=skip_modal,
            include_check05_detail=include_check05_detail,
            timeout=timeout,
        )

    res = collect_check06_result(psi_client, include_check05_detail=include_check05_detail)
    res["modal_appeared"] = modal_appeared
    res["inspection_ran"] = inspection_ran
    return res


def wait_for_password_modal_feedback(
    psi_client: Dict[str, Any],
    keywords: Tuple[str, ...],
    timeout: float = 8.0,
) -> Tuple[str, bool]:
    """
    암호 입력 모달 제출 후 노출되는 인라인 에러 메시지 또는 별도 팝업 안내 문구를 감지합니다.
    반환값: (감지된 문구, 별도 팝업 확인 버튼을 닫았는지 여부)
    """
    ensure_psi_client_alive(psi_client)
    ctrl = psi_client["ctrl"]
    result_page: InspectionResultPage = psi_client["result_page"]
    deadline = time.time() + timeout
    last_texts: List[str] = []

    while time.time() < deadline:
        inline_err = get_windows_password_modal_error(ctrl.hwnd)
        if inline_err and any(kw in inline_err for kw in keywords):
            print(f">>> [Check06 모달 피드백 - 인라인] {inline_err!r}")
            return inline_err, False

        try:
            win = result_page._get_app_window()
            texts = [
                (t.element_info.name or "").strip()
                for t in win.descendants(control_type="Text")
                if (t.element_info.name or "").strip()
            ]
            last_texts = texts
            hit = next((t for t in texts if any(kw in t for kw in keywords)), "")
            if hit:
                # 별도 팝업(암호 입력 Edit 없이 확인 버튼만 있는 경우 또는 별도 알림 창)이면 닫아줌
                dismissed = False
                if not is_windows_password_modal_open(ctrl.hwnd):
                    for b in win.descendants(control_type="Button"):
                        nm = (b.element_info.name or "").strip()
                        if nm in ("확인", "닫기"):
                            try:
                                b.invoke()
                            except Exception:
                                result_page._click_element(b)
                            dismissed = True
                            time.sleep(0.4)
                            break
                print(f">>> [Check06 모달 피드백 - 전체텍스트] {hit!r} (popup_dismissed={dismissed})")
                return hit, dismissed
        except Exception:
            pass
        time.sleep(0.2)

    raise TimeoutError(
        f"암호 모달 피드백({keywords}) 대기 시간 초과({timeout}s, 최근 텍스트={last_texts[-8:]!r})"
    )


def click_check06_action_button(
    psi_client: Dict[str, Any],
    expected_status: Optional[str] = "취약",
) -> None:
    """점검결과 화면에서 6번 항목의 '조치' 버튼을 클릭합니다."""
    ensure_psi_client_alive(psi_client)
    result_page: InspectionResultPage = psi_client["result_page"]
    result_page.bring_to_front()

    status, btn = result_page.get_item_info(item_name=ITEM_KEYWORD, check_num=CHECK_NUM)
    if expected_status is not None:
        assert status == expected_status, (
            f"6번 항목 '조치' 클릭 전 기대 상태={expected_status!r}, 실제={status!r}"
        )
    assert btn is not None and btn.element_info.name == "조치", (
        f"6번 항목에서 '조치' 버튼을 찾지 못했습니다 (현재 버튼={btn.element_info.name if btn else None!r})"
    )
    print(f">>> [Check06 조치] 6번 항목 '조치' 버튼 클릭 (현재상태={status!r}, rect={btn.rectangle()})")
    try:
        btn.invoke()
    except Exception:
        result_page._click_element(btn)


def handle_win_login_confirm_modal(
    psi_client: Dict[str, Any],
    timeout: float = 10.0,
) -> Tuple[str, str]:
    """
    flagCode3:67108864 ON 상태에서 6번 '조치' 클릭 후 노출되는 모달을 판별/처리합니다.
    반환값: ('win_login_modal', msg) 또는 ('product_change_modal', title)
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
                        print(f">>> [Check06 로그인옵션 안내 모달] 감지 -> '{nm}' 클릭 ({modal_msg!r})")
                        try:
                            b.invoke()
                        except Exception:
                            result_page._click_element(b)
                        time.sleep(0.5)
                        return "win_login_modal", modal_msg
                if is_windows_settings_open():
                    print(f">>> [Check06 로그인옵션 안내] Windows 설정 창 이미 오픈 감지 ({modal_msg!r})")
                    return "win_login_modal", modal_msg

            if pw_modal.is_open():
                print(
                    ">>> [Check06 로그인옵션 안내 모달] 정책 동기화 지연 감지: "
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
    assert CHECK_NUM in score_map, f"/pcsafeManage에서 6번 항목 배점을 찾지 못했습니다: {items[:7]}"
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


def format_row_diffs(
    before_rows: List[Dict[str, Any]],
    after_rows: List[Dict[str, Any]],
) -> List[str]:
    before_map = {int(r["no"]): r["status"] for r in before_rows}
    after_map = {int(r["no"]): r["status"] for r in after_rows}
    return [
        f"#{no}: {before_map.get(no)}->{after_st}"
        for no, after_st in sorted(after_map.items())
        if before_map.get(no) != after_st
    ]
