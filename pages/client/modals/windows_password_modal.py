"""
보안점검 실행 시 노출되는 '윈도우 로그인 암호를 입력해 주세요' 모달 처리 헬퍼
- 점검 시작 / 재점검 시 Windows 로그인 암호 입력 모달이 감지되면
  지정된 암호를 입력하고 '확인' 버튼을 클릭하여 점검이 정상 진행되도록 합니다.
"""

import ctypes
import os
import time
from typing import Optional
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


def handle_windows_password_modal_if_present(
    hwnd: int,
    password: Optional[str] = None,
) -> bool:
    """
    '윈도우 로그인 암호를 입력해 주세요' 모달이 화면에 노출되어 있으면
    암호를 입력하고 '확인' 버튼을 클릭한 뒤 True를 반환합니다.
    모달이 없으면 즉시 False를 반환합니다.
    """
    if not hwnd or not win32gui.IsWindow(hwnd):
        return False

    target_h = _resolve_target_hwnd(hwnd)
    try:
        app = Application(backend="uia").connect(handle=target_h)
        win = app.window(handle=target_h)
        descendants = win.descendants()
    except Exception:
        return False

    has_modal_title = False
    edit_elem = None
    confirm_btn = None

    for d in descendants:
        try:
            ct = d.element_info.control_type
            name = (d.element_info.name or "").strip()
        except Exception:
            continue

        if ct == "Text" and _MODAL_TITLE_KEYWORD in name:
            has_modal_title = True
        elif ct == "Edit":
            edit_elem = d
        elif ct == "Button" and name == "확인":
            confirm_btn = d

    if not has_modal_title or edit_elem is None or confirm_btn is None:
        return False

    pwd = DEFAULT_WINDOWS_PASSWORD if password is None else password
    print(">>> [WindowsPasswordModal] '윈도우 로그인 암호를 입력해 주세요' 모달 감지 -> 암호 입력 및 확인 진행")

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

    if cur_val:
        _post_key(target_h, win32con.VK_END)
        for _ in range(len(cur_val) + 4):
            _post_key(target_h, win32con.VK_BACK)
        time.sleep(0.05)

    if pwd:
        _post_text(target_h, pwd)
        time.sleep(0.15)

    try:
        _post_click(target_h, confirm_btn)
    except Exception:
        confirm_btn.invoke()

    time.sleep(0.5)
    return True
