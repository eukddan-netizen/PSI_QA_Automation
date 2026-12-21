"""
5번 점검(로그인 암호 안전성) 조치 시 노출되는 '윈도우 계정 암호 변경' 모달 Page Object
- 타이틀: '윈도우 계정 암호 변경' (cls='modal-title')
- 입력 필드 3종: '현재 암호', '새 암호', '새 암호 확인' (cls='pw-input')
- 실시간 충족 기준 리스트(9자 이상 / 8자 이상, 대문자/소문자/숫자/특수문자 포함)
- 버튼: '변경' (btn btn-primary, 조건 미충족 시 disabled), '취소' (btn btn-secondary)
- 에러/경고 문구 파싱:
  * '⚠️현재 암호가 올바르지 않습니다.'
  * '입력할 수 없는 문자가 포함되어 있습니다.'
  * 기타 안내 문구
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional
import win32con
import win32gui
from pywinauto import Application

from pages.client.modals.windows_password_modal import (
    _post_click,
    _post_key,
    _post_text,
    _resolve_target_hwnd,
)


class PasswordChangeModalPage:
    """내PC보안점검 '윈도우 계정 암호 변경' 조치 모달 Page Object"""

    MODAL_TITLE = "윈도우 계정 암호 변경"
    FIELD_CURRENT = "현재 암호"
    FIELD_NEW = "새 암호"
    FIELD_CONFIRM = "새 암호 확인"

    def __init__(self, hwnd: int):
        self.hwnd = hwnd

    def _connect_window(self):
        target_h = _resolve_target_hwnd(self.hwnd)
        app = Application(backend="uia").connect(handle=target_h)
        return target_h, app.window(handle=target_h)

    def _safe_descendants(self, win, control_type: Optional[str] = None, retries: int = 3) -> List[Any]:
        for _ in range(retries):
            try:
                if control_type:
                    return list(win.descendants(control_type=control_type))
                return list(win.descendants())
            except (KeyError, Exception):
                time.sleep(0.15)
        return []

    def is_open(self) -> bool:
        """'윈도우 계정 암호 변경' 모달이 현재 화면에 열려 있는지 확인"""
        if not self.hwnd or not win32gui.IsWindow(self.hwnd):
            return False
        try:
            _, win = self._connect_window()
            has_title = any(
                (t.element_info.name or "").strip() == self.MODAL_TITLE
                for t in self._safe_descendants(win, control_type="Text")
            )
            if not has_title:
                return False
            edit_names = {
                (e.element_info.name or "").strip()
                for e in self._safe_descendants(win, control_type="Edit")
            }
            return self.FIELD_CURRENT in edit_names and self.FIELD_NEW in edit_names
        except Exception:
            return False

    def wait_until_open(self, timeout: float = 10.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.is_open():
                time.sleep(0.25)
                return True
            time.sleep(0.2)
        return False

    def wait_until_closed(self, timeout: float = 10.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not self.is_open():
                return True
            time.sleep(0.2)
        return False

    def _get_edit_map(self) -> Dict[str, Any]:
        target_h, win = self._connect_window()
        edits: Dict[str, Any] = {}
        for e in self._safe_descendants(win, control_type="Edit"):
            nm = (e.element_info.name or "").strip()
            if nm:
                edits[nm] = (target_h, e)
        return edits

    def _clear_and_type(self, target_h: int, edit_elem: Any, text: str) -> None:
        try:
            edit_elem.set_focus()
        except Exception:
            pass
        _post_click(target_h, edit_elem)
        time.sleep(0.08)

        try:
            cur_val = edit_elem.iface_value.CurrentValue or ""
        except Exception:
            cur_val = ""
        del_count = max(len(cur_val) + 6, 32)
        _post_key(target_h, win32con.VK_END)
        for _ in range(del_count):
            _post_key(target_h, win32con.VK_BACK)
        time.sleep(0.05)

        if text:
            _post_text(target_h, text)
            time.sleep(0.18)

    def fill_fields(
        self,
        current_pw: str,
        new_pw: str,
        confirm_pw: Optional[str] = None,
    ) -> None:
        """현재 암호, 새 암호, 새 암호 확인 3개 입력란에 문자열을 순차 입력합니다."""
        confirm_val = new_pw if confirm_pw is None else confirm_pw
        edits = self._get_edit_map()
        for key, val in (
            (self.FIELD_CURRENT, current_pw),
            (self.FIELD_NEW, new_pw),
            (self.FIELD_CONFIRM, confirm_val),
        ):
            if key not in edits:
                raise RuntimeError(f"암호 변경 모달에서 '{key}' 입력란을 찾지 못했습니다: {list(edits.keys())}")
            target_h, elem = edits[key]
            self._clear_and_type(target_h, elem, val)

    def set_new_password_only(self, new_pw: str, confirm_pw: Optional[str] = None) -> None:
        """현재 암호는 유지한 채 새 암호 및 새 암호 확인 입력란만 갱신합니다."""
        confirm_val = new_pw if confirm_pw is None else confirm_pw
        edits = self._get_edit_map()
        for key, val in ((self.FIELD_NEW, new_pw), (self.FIELD_CONFIRM, confirm_val)):
            if key not in edits:
                raise RuntimeError(f"암호 변경 모달에서 '{key}' 입력란을 찾지 못했습니다.")
            target_h, elem = edits[key]
            self._clear_and_type(target_h, elem, val)

    def _find_button(self, label: str):
        target_h, win = self._connect_window()
        for b in self._safe_descendants(win, control_type="Button"):
            if (b.element_info.name or "").strip() == label:
                return target_h, b
        return target_h, None

    def is_change_button_enabled(self) -> bool:
        """'변경' 버튼의 활성화(is_enabled) 여부를 반환합니다."""
        _, btn = self._find_button("변경")
        if btn is None:
            return False
        try:
            return bool(btn.is_enabled())
        except Exception:
            return False

    def click_change(self) -> bool:
        """'변경' 버튼을 클릭합니다. 비활성 상태이면 False를 반환합니다."""
        target_h, btn = self._find_button("변경")
        if btn is None:
            return False
        try:
            if not btn.is_enabled():
                return False
        except Exception:
            pass
        print(">>> [PasswordChangeModal] '변경' 버튼 클릭")
        try:
            btn.invoke()
        except Exception:
            _post_click(target_h, btn)
        time.sleep(0.5)
        return True

    def click_cancel(self) -> bool:
        """'취소' 버튼을 클릭하고 모달이 닫힐 때까지 대기합니다."""
        target_h, btn = self._find_button("취소")
        if btn is None:
            return False
        print(">>> [PasswordChangeModal] '취소' 버튼 클릭")
        try:
            btn.invoke()
        except Exception:
            _post_click(target_h, btn)
        return self.wait_until_closed(timeout=5.0)

    def get_checklist_status(self) -> Dict[str, bool]:
        """모달 내 실시간 암호 기준 체크리스트({항목명: 충족여부}) 반환"""
        _, win = self._connect_window()
        status: Dict[str, bool] = {}
        for item in self._safe_descendants(win, control_type="ListItem"):
            nm = (item.element_info.name or "").strip()
            cls = item.element_info.class_name or ""
            if not nm:
                continue
            is_pass = "pass" in cls or "✓" in nm
            clean_name = nm.lstrip("✓✕ ").strip()
            if clean_name:
                status[clean_name] = is_pass
        return status

    def get_modal_texts(self) -> List[str]:
        """모달 영역 내 모든 텍스트 요소 문자열 목록 반환"""
        _, win = self._connect_window()
        texts: List[str] = []
        for t in self._safe_descendants(win, control_type="Text"):
            nm = (t.element_info.name or "").strip()
            if not nm:
                continue
            try:
                r = t.rectangle()
                if 240 <= r.top <= 820 and 650 <= r.left <= 1300:
                    texts.append(nm)
            except Exception:
                continue
        return texts

    def get_error_message(self) -> str:
        """모달 내 경고/에러 메시지(현재 암호 불일치, 비허용 문자, 정책 위배 등) 반환"""
        error_keywords = (
            "올바르지 않습니다",
            "입력할 수 없는 문자",
            "사용자 이름",
            "일치하지 않습니다",
            "정책에 위배",
            "실패",
            "오류",
            "⚠️",
        )
        for txt in self.get_modal_texts():
            if any(kw in txt for kw in error_keywords):
                return txt
        return ""

    def dismiss_completion_alert_if_present(self, timeout: float = 3.0) -> str:
        """암호 변경 성공 후 확인/완료 알림 모달이 노출되면 닫고 문구를 반환합니다."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.is_open():
                time.sleep(0.2)
                continue
            try:
                target_h, win = self._connect_window()
                texts = [
                    (t.element_info.name or "").strip()
                    for t in self._safe_descendants(win, control_type="Text")
                    if (t.element_info.name or "").strip()
                ]
                msg = next(
                    (
                        t
                        for t in texts
                        if any(k in t for k in ("변경되었습니다", "변경 완료", "암호가 변경", "조치 완료"))
                    ),
                    "",
                )
                if msg:
                    for b in self._safe_descendants(win, control_type="Button"):
                        if (b.element_info.name or "").strip() in ("확인", "닫기"):
                            try:
                                b.invoke()
                            except Exception:
                                _post_click(target_h, b)
                            time.sleep(0.4)
                            return msg
            except Exception:
                pass
            time.sleep(0.2)
        return ""
