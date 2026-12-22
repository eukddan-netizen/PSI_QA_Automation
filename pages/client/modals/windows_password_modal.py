"""
보안점검 실행 시 노출되는 '윈도우 로그인 암호를 입력해 주세요' 모달 처리 헬퍼
- 점검 시작 / 재점검 시 Windows 로그인 암호 입력 모달이 감지되면
  지정된 암호를 입력하고 '확인' 버튼을 클릭하거나 '건너뛰기'를 선택할 수 있습니다.
- 5번 점검(로그인 암호 안전성)에서 오입력 에러 메시지, 건너뛰기, 빈 암호 입력,
  암호 저장 ON/OFF 모달 노출 여부 검증을 위한 세부 제어 함수를 함께 제공합니다.
"""

import ctypes
import os
import time
from typing import Optional, Tuple
import win32con
import win32gui
from pywinauto import Application


DEFAULT_WINDOWS_PASSWORD = os.environ.get("PSI_WINDOWS_PASSWORD", "47tfhn")
_MODAL_TITLE_KEYWORD = "윈도우 로그인 암호"


def _resolve_target_hwnd(hwnd: int) -> int:
    """메인 HWND 또는 크롬 웹뷰 HWND에서 UIA 대상 웹뷰 HWND를 반환합니다."""
    if not hwnd:
        return hwnd
    cls_self = win32gui.GetClassName(hwnd)
    if "Chrome_WidgetWin_1" in cls_self or "Chrome_Render" in cls_self:
        return hwnd

    target_h = None

    def cb_child(ch, _):
        nonlocal target_h
        cls = win32gui.GetClassName(ch)
        if "Chrome_WidgetWin_1" in cls or "Chrome_Render" in cls:
            target_h = ch

    win32gui.EnumChildWindows(hwnd, cb_child, None)
    return target_h or hwnd


def _post_click(target_h: int, elem) -> None:
    """물리 마우스 이동 없이 ScreenToClient + PostMessage로 요소를 클릭합니다."""
    rect = elem.rectangle()
    cx = (rect.left + rect.right) // 2
    cy = (rect.top + rect.bottom) // 2
    local_x, local_y = win32gui.ScreenToClient(target_h, (cx, cy))
    l_param = ((local_y & 0xFFFF) << 16) | (local_x & 0xFFFF)
    win32gui.PostMessage(target_h, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, l_param)
    time.sleep(0.06)
    win32gui.PostMessage(target_h, win32con.WM_LBUTTONUP, 0, l_param)


def _post_key(target_h: int, vk_code: int) -> None:
    user32 = ctypes.windll.user32
    user32.PostMessageW(target_h, win32con.WM_KEYDOWN, vk_code, 0)
    time.sleep(0.01)
    user32.PostMessageW(target_h, win32con.WM_KEYUP, vk_code, 0)


def _post_text(target_h: int, text: str) -> None:
    user32 = ctypes.windll.user32
    for ch in text:
        user32.PostMessageW(target_h, win32con.WM_CHAR, ord(ch), 0)
        time.sleep(0.01)


def _inspect_modal_elements(hwnd: int) -> Tuple[int, bool, Optional[object], Optional[object], Optional[object], str]:
    """
    모달 UIA 요소 일괄 조회.
    반환: (target_h, is_open, edit_elem, confirm_btn, skip_btn, error_text)
    """
    if not hwnd or not win32gui.IsWindow(hwnd):
        return 0, False, None, None, None, ""

    target_h = _resolve_target_hwnd(hwnd)
    try:
        app = Application(backend="uia").connect(handle=target_h)
        win = app.window(handle=target_h)
        descendants = win.descendants()
    except Exception:
        return target_h, False, None, None, None, ""

    has_modal_title = False
    edit_elem = None
    confirm_btn = None
    skip_btn = None
    error_text = ""

    for d in descendants:
        try:
            ct = d.element_info.control_type
            name = (d.element_info.name or "").strip()
        except Exception:
            continue

        if ct == "Text":
            if _MODAL_TITLE_KEYWORD in name:
                has_modal_title = True
            elif any(
                kw in name
                for kw in ("일치하지 않습니다", "올바르지 않습니다", "만료되었습니다", "실패", "⚠️")
            ):
                error_text = name
        elif ct == "Edit" and edit_elem is None:
            edit_elem = d
        elif ct == "Button":
            if name == "확인" and confirm_btn is None:
                confirm_btn = d
            elif "건너뛰기" in name and skip_btn is None:
                skip_btn = d

    is_open = bool(has_modal_title and edit_elem is not None and confirm_btn is not None)
    return target_h, is_open, edit_elem, confirm_btn, skip_btn, error_text


def is_windows_password_modal_open(hwnd: int) -> bool:
    """'윈도우 로그인 암호를 입력해 주세요' 모달이 현재 화면에 열려 있는지 반환"""
    _, is_open, _, _, _, _ = _inspect_modal_elements(hwnd)
    return is_open


def wait_for_windows_password_modal(hwnd: int, timeout: float = 10.0) -> bool:
    """암호 입력 모달이 열릴 때까지 대기하고 열리면 True, 미노출 시 False 반환"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if is_windows_password_modal_open(hwnd):
            return True
        time.sleep(0.2)
    return False


def get_windows_password_modal_error(hwnd: int) -> str:
    """암호 입력 모달 내 경고/에러 메시지 텍스트 반환 (없으면 빈 문자열)"""
    _, is_open, _, _, _, err = _inspect_modal_elements(hwnd)
    return err if is_open else ""


def click_windows_password_skip(hwnd: int) -> bool:
    """암호 입력 모달에서 '건너뛰기' 버튼을 클릭합니다."""
    target_h, is_open, _, _, skip_btn, _ = _inspect_modal_elements(hwnd)
    if not is_open or skip_btn is None:
        return False

    print(">>> [WindowsPasswordModal] '건너뛰기' 버튼 클릭")
    try:
        skip_btn.invoke()
    except Exception:
        _post_click(target_h, skip_btn)
    time.sleep(0.4)
    return True


def submit_windows_password(hwnd: int, password: str) -> bool:
    """
    암호 입력 모달에 지정된 문자열(빈 문자열 포함)을 입력하고 '확인' 버튼을 클릭합니다.
    모달이 열려 있지 않으면 False를 반환합니다.
    """
    target_h, is_open, edit_elem, confirm_btn, _, _ = _inspect_modal_elements(hwnd)
    if not is_open or edit_elem is None or confirm_btn is None:
        return False

    print(f">>> [WindowsPasswordModal] 암호 입력(길이={len(password)}) 및 '확인' 클릭")
    try:
        edit_elem.set_focus()
    except Exception:
        pass
    _post_click(target_h, edit_elem)
    time.sleep(0.1)

    try:
        cur_val = edit_elem.iface_value.CurrentValue or ""
    except Exception:
        cur_val = ""

    del_count = max(len(cur_val) + 4, 24)
    _post_key(target_h, win32con.VK_END)
    for _ in range(del_count):
        _post_key(target_h, win32con.VK_BACK)
    time.sleep(0.05)

    if password:
        _post_text(target_h, password)
        time.sleep(0.15)

    try:
        _post_click(target_h, confirm_btn)
    except Exception:
        confirm_btn.invoke()

    time.sleep(0.5)
    return True


def handle_windows_password_modal_if_present(
    hwnd: int,
    password: Optional[str] = None,
    fallback_to_skip: bool = True,
) -> bool:
    """
    '윈도우 로그인 암호를 입력해 주세요' 모달이 화면에 노출되어 있으면
    암호를 입력하고 '확인' 버튼을 클릭한 뒤 True를 반환합니다.
    이전 제출에서 인증 오류(불일치/만료 등)가 이미 표시된 상태라면
    fallback_to_skip=True일 때 '건너뛰기'로 폴백하여 점검 진행을 이어갑니다.
    모달이 없으면 즉시 False를 반환합니다.
    """
    _, is_open, _, _, skip_btn, error_text = _inspect_modal_elements(hwnd)
    if not is_open:
        return False

    if error_text and fallback_to_skip and skip_btn is not None:
        print(
            f">>> [WindowsPasswordModal] 암호 인증 오류({error_text!r}) 감지 -> '건너뛰기'로 폴백 처리"
        )
        return click_windows_password_skip(hwnd)

    pwd = DEFAULT_WINDOWS_PASSWORD if password is None else password
    return submit_windows_password(hwnd, pwd)
