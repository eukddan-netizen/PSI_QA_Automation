"""
5. 로그인 암호 안전성 점검 전용 Windows 계정 암호 및 설정 창 제어 컨트롤러
- 현재 로그인된 로컬 계정 이름 조회 (get_current_username)
- 관리자 권한 `net user <username> <password>`를 통한 안전한 암호 변경 및 빈 암호("") 설정
- 기본 테스트 암호(47tfhn, 환경변수 PSI_WINDOWS_PASSWORD) 원복 보장
- Windows '설정 > 로그인 옵션' 창 오픈 감지 및 정리 (조치 방식 3 검증용)
"""

from __future__ import annotations

import os
import subprocess
import time
from typing import List, Optional, Tuple
import win32con
import win32gui
import win32process
from pywinauto import Desktop

DEFAULT_TEST_PASSWORD = os.environ.get("PSI_WINDOWS_PASSWORD", "47tfhn")

# 테스트용 안전 암호 (기본 9자 이상, 3종 이상 조합, 사용자명 미포함)
SAFE_SAMPLE_PASSWORDS = {
    "lower_upper_special": "qweQWE!@#",
    "lower_upper_digit": "qweQWE123",
    "lower_special_digit": "qwe!@#123",
    "upper_special_digit": "QWE!@#123",
    "all_four": "qweQWE12!",
    "with_space": "qweQWE 12",
}


def get_current_username() -> str:
    """현재 실행 중인 Windows 사용자 계정명 반환 (예: 'test2')"""
    return (os.environ.get("USERNAME") or "").strip() or "test2"


def set_windows_password(password: str, username: Optional[str] = None) -> None:
    """
    관리자 권한 `net user <username> <password>`로 로컬 Windows 계정 비밀번호를 설정합니다.
    빈 문자열("")을 전달하면 암호 미설정(빈 암호) 상태로 변경됩니다.
    보안을 위해 로그에는 비밀번호 평문 대신 길이만 기록합니다.
    """
    user = username or get_current_username()
    res = subprocess.run(
        ["net", "user", user, password],
        capture_output=True,
        text=True,
        encoding="cp949",
        errors="ignore",
        timeout=15,
    )
    if res.returncode != 0:
        raise RuntimeError(
            f"Windows 계정({user}) 암호 변경 실패 (rc={res.returncode}): "
            f"{(res.stderr or res.stdout or '').strip()}"
        )
    print(f">>> [PasswordController] 계정({user}) 암호 변경 완료 (길이={len(password)}자)")


def ensure_default_password(username: Optional[str] = None) -> None:
    """현재 테스트 계정의 Windows 비밀번호를 기본 테스트 암호(47tfhn)로 원복합니다."""
    set_windows_password(DEFAULT_TEST_PASSWORD, username=username)


def _find_windows_settings_hwnds() -> List[Tuple[int, str]]:
    """현재 표시 중인 Windows '설정' (Settings) 창 핸들 목록 반환"""
    found: List[Tuple[int, str]] = []

    def _cb(h, _):
        if not win32gui.IsWindowVisible(h):
            return
        cls = (win32gui.GetClassName(h) or "").strip()
        title = (win32gui.GetWindowText(h) or "").strip()
        if cls == "ApplicationFrameWindow" and title in ("설정", "Settings"):
            found.append((h, title))

    win32gui.EnumWindows(_cb, None)
    return found


def is_windows_settings_open() -> bool:
    """Windows '설정' 창이 열려 있는지 여부 반환"""
    return len(_find_windows_settings_hwnds()) > 0


def wait_for_windows_settings(timeout: float = 15.0) -> Tuple[int, str]:
    """
    Windows '설정' (로그인 옵션) 창이 열릴 때까지 대기하고 (hwnd, 텍스트 요약) 반환.
    미오픈 시 TimeoutError 발생.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        wins = _find_windows_settings_hwnds()
        if wins:
            hwnd, title = wins[0]
            time.sleep(0.8)
            summary = title
            try:
                dwin = Desktop(backend="uia").window(handle=hwnd)
                texts = [
                    (t.element_info.name or "").strip()
                    for t in dwin.descendants(control_type="Text")
                    if (t.element_info.name or "").strip()
                ]
                if texts:
                    summary = " | ".join(texts[:20])
            except Exception:
                pass
            print(f">>> [PasswordController] Windows 설정 창 감지: hwnd={hwnd}, 요약={summary[:120]!r}")
            return hwnd, summary
        time.sleep(0.3)
    raise TimeoutError(f"Windows '설정(로그인 옵션)' 창이 {timeout}초 내에 열리지 않았습니다.")


def close_windows_settings(timeout: float = 5.0) -> None:
    """열려 있는 모든 Windows '설정' 창을 닫습니다."""
    wins = _find_windows_settings_hwnds()
    for hwnd, _ in wins:
        try:
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        except Exception:
            pass
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not _find_windows_settings_hwnds():
            return
        time.sleep(0.2)
    # 잔여 SystemSettings.exe 프로세스 정리
    try:
        subprocess.run(
            ["taskkill", "/F", "/IM", "SystemSettings.exe"],
            capture_output=True,
            timeout=5,
        )
    except Exception:
        pass
