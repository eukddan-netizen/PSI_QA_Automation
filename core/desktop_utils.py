"""
Windows 데스크톱 세션 관리 유틸리티
에이전트의 격리된 백그라운드 가상 데스크톱에서
사용자의 실제 물리 모니터 화면('Default' Desktop)으로 스레드를 전환합니다.
"""

import ctypes
import json
import os
import subprocess
import time
from datetime import datetime
from typing import Any, Dict, Optional, Set, Tuple
import win32api
import win32con
import win32gui
import win32process
import win32service

user32 = ctypes.windll.user32

_DEBUG_CAPTURE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "reports",
    "debug_captures",
)


def _iter_child_hwnds(hwnd: int):
    """지정된 창의 모든 자식 윈도우 핸들 목록을 반환합니다."""
    children = []
    try:
        win32gui.EnumChildWindows(hwnd, lambda ch, _: children.append(ch), None)
    except Exception:
        pass
    return children


def is_window_topmost_at_point(hwnd: int, x: int, y: int) -> Tuple[bool, int, str]:
    """
    화면 좌표 (x, y)의 최상단 창이 지정된 hwnd(또는 그 자식 창)인지 확인합니다.
    반환값: (소유 여부, 실제 최상단 루트 HWND, 해당 창 제목)
    """
    if not hwnd or not win32gui.IsWindow(hwnd):
        return False, 0, ""
    try:
        pt_hwnd = win32gui.WindowFromPoint((int(x), int(y)))
        if not pt_hwnd:
            return False, 0, ""
        # GA_ROOT = 2
        root_hwnd = user32.GetAncestor(pt_hwnd, 2) or pt_hwnd
        if pt_hwnd == hwnd or root_hwnd == hwnd or win32gui.IsChild(hwnd, pt_hwnd):
            return True, root_hwnd, win32gui.GetWindowText(root_hwnd) or ""
        return False, root_hwnd, win32gui.GetWindowText(root_hwnd) or ""
    except Exception:
        return False, 0, ""


def force_window_repaint(hwnd: int, method: str = "redraw") -> None:
    """
    Chromium 임베디드 웹뷰(Chrome_WidgetWin_1 등)가 흰 화면으로 고착된 경우
    단계적으로 리페인트/컴포지터 재그리기를 유도합니다.
    - method='redraw': 메인 및 자식 창 RedrawWindow / UpdateWindow
    - method='nudge': 창 폭 1px 미세 조정 후 원복하여 WM_SIZE / surface 재커밋 유도
    - method='minimize_restore': 최소화 -> 복원 + 전면 활성화로 WasHidden -> WasShown 전환 유도
    """
    if not hwnd or not win32gui.IsWindow(hwnd):
        return

    def _do_redraw() -> None:
        rdw_flags = (
            win32con.RDW_INVALIDATE
            | win32con.RDW_ERASE
            | win32con.RDW_ALLCHILDREN
            | win32con.RDW_UPDATENOW
            | win32con.RDW_FRAME
        )
        targets = [hwnd] + _iter_child_hwnds(hwnd)
        for h in targets:
            try:
                if win32gui.IsWindow(h):
                    win32gui.InvalidateRect(h, None, True)
                    win32gui.RedrawWindow(h, None, None, rdw_flags)
                    win32gui.UpdateWindow(h)
            except Exception:
                continue

    if method == "redraw":
        _do_redraw()
        return

    if method == "nudge":
        try:
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            width = right - left
            height = bottom - top
            if width > 100 and height > 100:
                flags = win32con.SWP_NOMOVE | win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE
                win32gui.SetWindowPos(hwnd, 0, 0, 0, width + 1, height, flags)
                time.sleep(0.08)
                win32gui.SetWindowPos(hwnd, 0, 0, 0, width, height, flags)
                time.sleep(0.12)
        except Exception:
            pass
        _do_redraw()
        return

    if method == "minimize_restore":
        try:
            win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
            time.sleep(0.25)
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            time.sleep(0.2)
            bring_window_to_front(hwnd)
            time.sleep(0.25)
        except Exception:
            pass
        _do_redraw()


def has_webview_d3d_window(hwnd: int) -> bool:
    """
    지정된 창(예: taKeeper.exe) 내부에 Edge WebView2의 화면 출력 창
    ('Intermediate D3D Window')이 정상적으로 생성·부착되어 있는지 확인합니다.
    """
    if not hwnd or not win32gui.IsWindow(hwnd):
        return False
    for ch in _iter_child_hwnds(hwnd):
        try:
            if win32gui.GetClassName(ch) == "Intermediate D3D Window":
                return True
        except Exception:
            continue
    return False


def wait_for_webview_d3d_window(hwnd: int, timeout: float = 8.0) -> bool:
    """
    WebView2의 화면 출력 창('Intermediate D3D Window')이 생성될 때까지 대기합니다.
    초기화 완료 전에 강제 Z-Order 전환(TOPMOST/NOTOPMOST)을 걸어 D3D 창 바인딩이
    누락되는 현상(영구 흰 화면)을 방지하기 위해 창 활성화 전에 호출합니다.
    """
    deadline = time.time() + max(0.5, timeout)
    while time.time() < deadline:
        if not hwnd or not win32gui.IsWindow(hwnd):
            return False
        if has_webview_d3d_window(hwnd):
            return True
        time.sleep(0.08)
    return has_webview_d3d_window(hwnd)


def is_window_blank_white(hwnd: int, white_threshold: int = 245, ratio_threshold: float = 0.97) -> Tuple[bool, float]:
    """
    지정된 창 내부 영역(테두리 제외)을 샘플링 캡처하여
    Chromium 웹뷰가 완전 흰색 화면(White Screen)으로 멈춰 있는지 판별합니다.
    반환값: (흰 화면 여부, 흰색 픽셀 비율 0.0~1.0)
    """
    if not hwnd or not win32gui.IsWindow(hwnd) or not win32gui.IsWindowVisible(hwnd):
        return False, 0.0

    try:
        from PIL import ImageGrab

        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        w = right - left
        h = bottom - top
        if w < 120 or h < 120:
            return False, 0.0

        # 창 중앙이 다른 창(대시보드 등)에 가려져 있으면 흰 화면 오판 방지를 위해 False 반환
        cx = (left + right) // 2
        cy = (top + bottom) // 2
        is_top, _, _ = is_window_topmost_at_point(hwnd, cx, cy)
        if not is_top:
            return False, 0.0

        # 창 테두리·그림자를 제외한 내부 85% 영역 샘플링
        pad_x = max(20, int(w * 0.08))
        pad_y = max(45, int(h * 0.10))
        bbox = (left + pad_x, top + pad_y, right - pad_x, bottom - pad_y)
        if bbox[2] <= bbox[0] + 20 or bbox[3] <= bbox[1] + 20:
            return False, 0.0

        img = ImageGrab.grab(bbox=bbox).convert("RGB")
        # 빠른 판별을 위해 저해상도로 축소 샘플링
        thumb = img.resize((80, 60))
        pixels = list(thumb.get_flattened_data())
        if not pixels:
            return False, 0.0

        white_cnt = sum(
            1 for r, g, b in pixels
            if r >= white_threshold and g >= white_threshold and b >= white_threshold
        )
        ratio = white_cnt / len(pixels)
        return ratio >= ratio_threshold, ratio
    except Exception:
        return False, 0.0


def ensure_window_rendered(hwnd: int, label: str = "보안점검") -> bool:
    """
    DOM 로딩 완료 후에도 창이 흰색 화면으로 멈춰 있는 경우(Chromium 웹뷰 페인트 누락)
    단계별 리페인트(redraw -> nudge -> minimize_restore)를 수행해 화면을 복구합니다.
    이미 정상 렌더링되어 있으면 즉시 True를 반환합니다.
    """
    if not hwnd or not win32gui.IsWindow(hwnd):
        return False

    if not has_webview_d3d_window(hwnd):
        print(f">>> [{label}] WebView2 출력 창('Intermediate D3D Window') 누락 감지 (리페인트 불가 상태)")
        return False

    bring_window_to_front(hwnd)
    time.sleep(0.15)
    is_blank, ratio = is_window_blank_white(hwnd)
    if not is_blank:
        return True

    print(
        f">>> [{label}] 웹뷰 흰 화면 감지(흰색 비율={ratio:.1%}) -> 단계별 강제 리페인트 복구 시도..."
    )
    for method, wait_sec in (("redraw", 0.35), ("nudge", 0.45), ("minimize_restore", 0.65)):
        force_window_repaint(hwnd, method=method)
        time.sleep(wait_sec)
        bring_window_to_front(hwnd)
        time.sleep(0.1)
        is_blank, ratio = is_window_blank_white(hwnd)
        if not is_blank:
            print(f">>> [{label}] 웹뷰 흰 화면 복구 성공! (방식={method}, 흰색 비율={ratio:.1%})")
            return True
        print(f">>> [{label}] 리페인트({method}) 후에도 흰 화면 유지 (흰색 비율={ratio:.1%})")

    return False


def _save_debug_shield_captures(
    hwnd: int,
    bbox: Tuple[int, int, int, int],
    crop_img,
    context_label: str,
) -> Dict[str, str]:
    """방패 색상 판별 실패 시 원인 분석용 크롭/전체 창 스크린샷을 저장합니다."""
    saved: Dict[str, str] = {}
    try:
        from PIL import ImageGrab

        os.makedirs(_DEBUG_CAPTURE_DIR, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_label = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in context_label)

        crop_path = os.path.join(_DEBUG_CAPTURE_DIR, f"{safe_label}_{ts}_crop.png")
        crop_img.save(crop_path)
        saved["crop"] = crop_path

        if hwnd and win32gui.IsWindow(hwnd):
            wr = win32gui.GetWindowRect(hwnd)
            if wr[2] > wr[0] and wr[3] > wr[1]:
                win_path = os.path.join(_DEBUG_CAPTURE_DIR, f"{safe_label}_{ts}_window.png")
                ImageGrab.grab(bbox=wr).convert("RGB").save(win_path)
                saved["window"] = win_path
    except Exception as e:
        print(f">>> [디버그 캡처] 이미지 저장 중 예외: {e}")
    return saved


def analyze_shield_visual_state(
    hwnd: int,
    bbox: Tuple[int, int, int, int],
    context_label: str = "shield",
) -> Dict[str, Any]:
    """
    지정된 방패 영역(bbox)을 화면 캡처하여 색상 기반 상태('위험'/'양호'/'대기'/'알수없음')를 판별합니다.
    - 다른 창에 가려졌거나 웹뷰 흰 화면(red=blue=gray=0)이 감지되면
      단계별 전면 활성화 및 강제 리페인트(redraw -> nudge -> minimize_restore) 후 재측정합니다.
    - 최종 실패 시 원인 분석용 스크린샷을 reports/debug_captures/에 저장합니다.
    """
    from PIL import ImageGrab

    cx = (bbox[0] + bbox[2]) // 2
    cy = (bbox[1] + bbox[3]) // 2
    recovery_steps = (
        ("initial", 0.30),
        ("redraw", 0.40),
        ("nudge", 0.50),
        ("minimize_restore", 0.70),
    )

    last_result: Dict[str, Any] = {
        "state": "알수없음",
        "red": 0,
        "blue": 0,
        "gray": 0,
        "bbox": bbox,
    }
    last_crop = None
    last_topmost_info = ""

    for step_idx, (method, wait_sec) in enumerate(recovery_steps):
        if method == "initial":
            bring_window_to_front(hwnd)
        else:
            print(
                f">>> [방패 색상 복구] '{context_label}' 1차 판별 실패"
                f"(red={last_result['red']}, blue={last_result['blue']}, gray={last_result['gray']}, "
                f"최상단={last_topmost_info}) -> 리페인트({method}) 후 재측정 ({step_idx}/{len(recovery_steps) - 1})"
            )
            bring_window_to_front(hwnd)
            force_window_repaint(hwnd, method=method)

        time.sleep(wait_sec)

        is_top, top_hwnd, top_title = is_window_topmost_at_point(hwnd, cx, cy)
        last_topmost_info = f"own={is_top}(hwnd={top_hwnd}, title={top_title!r})"
        if not is_top:
            print(f">>> [방패 색상] 좌표({cx}, {cy})가 다른 창에 가려짐 감지: {last_topmost_info} -> 전면 재활성화")
            bring_window_to_front(hwnd)
            time.sleep(0.35)
            is_top, top_hwnd, top_title = is_window_topmost_at_point(hwnd, cx, cy)
            last_topmost_info = f"own={is_top}(hwnd={top_hwnd}, title={top_title!r})"

        crop = ImageGrab.grab(bbox=bbox).convert("RGB")
        pixels = list(crop.get_flattened_data())

        red = sum(1 for r, g, b in pixels if r > 150 and g < 90 and b < 90)
        blue = sum(1 for r, g, b in pixels if b > 170 and r < 100)
        gray = sum(1 for r, g, b in pixels if abs(r - g) < 20 and abs(g - b) < 20 and 80 < r < 230)

        if red > 800 and red > blue * 2:
            state = "위험"
        elif blue > 800 and blue > red * 2:
            state = "양호"
        elif gray > 800 and red < 150 and blue < 150:
            state = "대기"
        else:
            state = "알수없음"

        last_crop = crop
        last_result = {
            "state": state,
            "red": red,
            "blue": blue,
            "gray": gray,
            "bbox": bbox,
        }
        if state != "알수없음":
            if step_idx > 0:
                print(
                    f">>> [방패 색상 복구] 리페인트({method}) 후 정상 판별 성공: "
                    f"state='{state}' (red={red}, blue={blue}, gray={gray})"
                )
            return last_result

    # 최종 실패 시 디버그용 캡처 저장 및 추가 진단 정보 첨부
    if last_crop is not None:
        saved = _save_debug_shield_captures(hwnd, bbox, last_crop, context_label=context_label)
        if saved:
            last_result["debug_capture"] = saved
            print(f">>> [방패 색상 실패 디버그 캡처 저장] {saved} (최상단={last_topmost_info})")
    last_result["topmost"] = last_topmost_info
    return last_result


def bring_window_to_front(hwnd: int) -> bool:
    """
    지정된 HWND 창을 최소화 해제(필요 시)하고 Windows 전경 잠금을 우회해 최상단으로 올립니다.
    """
    if not hwnd or not win32gui.IsWindow(hwnd):
        return False

    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        else:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)

        fg_hwnd = win32gui.GetForegroundWindow()
        fg_tid = win32process.GetWindowThreadProcessId(fg_hwnd)[0] if fg_hwnd else 0
        cur_tid = win32api.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        try:
            # Windows 11 전경 잠금으로 작업표시줄에서만 깜빡이는 현상을 방지하기 위해
            # TOPMOST -> NOTOPMOST 토글로 물리적으로 최상단 Z-Order로 끌어올림
            flags = win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_SHOWWINDOW
            win32gui.SetWindowPos(hwnd, win32con.HWND_TOPMOST, 0, 0, 0, 0, flags)
            win32gui.SetWindowPos(hwnd, win32con.HWND_NOTOPMOST, 0, 0, 0, 0, flags)
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
        return True
    except Exception:
        return False


def bring_chrome_to_front(title_hint: str = "", port: Optional[int] = None) -> bool:
    """
    Playwright/CDP로 제어 중인 관리자 웹 Chrome 창을 최상단으로 올립니다.
    """
    switch_to_user_desktop()
    debug_pids = _get_debug_chrome_pids(port)
    matched_hwnd = 0

    def cb(h, _):
        nonlocal matched_hwnd
        if matched_hwnd or not win32gui.IsWindowVisible(h):
            return
        if win32gui.GetClassName(h) != "Chrome_WidgetWin_1":
            return
        title = win32gui.GetWindowText(h) or ""
        if not title:
            return
        if debug_pids:
            _, pid = win32process.GetWindowThreadProcessId(h)
            if pid in debug_pids:
                matched_hwnd = h
                return
        if title_hint and title_hint in title:
            matched_hwnd = h
        elif any(k in title for k in ("TA-PRS", "192.168", "about:blank")):
            matched_hwnd = h

    win32gui.EnumWindows(cb, None)
    if matched_hwnd:
        return bring_window_to_front(matched_hwnd)
    return False


def is_already_on_user_desktop() -> bool:
    """현재 스레드가 이미 사용자의 실제 모니터('Default' 데스크톱)에 연결되어 있는지 확인합니다."""
    try:
        kernel32 = ctypes.windll.kernel32
        tid = kernel32.GetCurrentThreadId()
        hcur = user32.GetThreadDesktop(tid)
        name = win32service.GetUserObjectInformation(hcur, win32service.UOI_NAME)
        return (name or "").lower() == "default"
    except Exception:
        return False


def switch_to_user_desktop() -> bool:
    """
    현재 스레드를 사용자의 실제 모니터 화면인 'Default' 데스크톱으로 전환합니다.
    이미 'Default' 데스크톱에 연결되어 있는 경우 불필요한 중복 전환을 안전하게 건너뜁니다.
    """
    if is_already_on_user_desktop():
        return True

    try:
        hdesk = win32service.OpenDesktop("Default", 0, False, win32con.MAXIMUM_ALLOWED)
        ret = user32.SetThreadDesktop(int(hdesk))
        if ret:
            print(">>> [성공] 사용자의 실제 모니터 화면('Default' 데스크톱)으로 연결되었습니다!")
            return True
        else:
            return False
    except Exception:
        return False


def _get_debug_chrome_pids(port: Optional[int] = None) -> Set[int]:
    """원격 디버깅 포트로 실행된 자동화 전용 chrome.exe 프로세스 PID 목록을 반환합니다."""
    if port is not None:
        filter_expr = f"($_.CommandLine -match 'remote-debugging-port={port}') -or ($_.CommandLine -match 'chrome_psi_{port}')"
    else:
        filter_expr = "($_.CommandLine -match 'remote-debugging-port=') -or ($_.CommandLine -match 'chrome_psi_')"
    ps_cmd = (
        "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" "
        f"| Where-Object {{ {filter_expr} }} "
        "| Select-Object -ExpandProperty ProcessId"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=5,
        )
        pids: Set[int] = set()
        for line in res.stdout.splitlines():
            line = line.strip()
            if line.isdigit():
                pids.add(int(line))
        return pids
    except Exception:
        return set()


def _stop_debug_chrome(port: int, graceful: bool = True) -> None:
    """지정 디버깅 포트의 자동화 전용 크롬 프로세스만 안전하게 종료합니다. (사용자 개인 크롬은 건드리지 않음)"""
    if graceful:
        # 1. 정상 창 닫기(WM_CLOSE)를 먼저 시도하여 Chrome이 exit_type='Normal'로 종료되도록 유도
        graceful_cmd = (
            "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" "
            f"| Where-Object {{ $_.CommandLine -match 'remote-debugging-port={port}' }} "
            "| ForEach-Object { $p = Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue; "
            "if ($p -and $p.MainWindowHandle -ne 0) { $null = $p.CloseMainWindow() } }"
        )
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", graceful_cmd],
                capture_output=True,
                timeout=4,
            )
            deadline = time.time() + 2.0
            while time.time() < deadline:
                if not _get_debug_chrome_pids(port):
                    return
                time.sleep(0.2)
        except Exception:
            pass

    # 2. 남아있는 자동화 전용 프로세스(remote-debugging-port / chrome_psi_{port})만 정확히 정리 후 완전 종료 대기
    force_cmd = (
        "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" "
        f"| Where-Object {{ ($_.CommandLine -match 'remote-debugging-port={port}') -or ($_.CommandLine -match 'chrome_psi_{port}') }} "
        "| ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", force_cmd],
            capture_output=True,
            timeout=5,
        )
    except Exception:
        pass

    # 3. 자동화 전용 크롬 프로세스가 OS에서 완전히 해제될 때까지 대기 (다음 테스트 CDP/포커스 충돌 방지)
    wait_deadline = time.time() + 4.0
    while time.time() < wait_deadline:
        if not _get_debug_chrome_pids(port):
            break
        time.sleep(0.2)


def _sanitize_chrome_profile(user_data_dir: str) -> None:
    """
    크롬 프로필 Preferences를 사전 정리하여:
    1) 비정상 종료 후 재실행 시 뜨는 '페이지 복구' 버블 방지 (exit_type='Normal', exited_cleanly=True)
    2) 로그인 후 뜨는 '비밀번호 저장' 버블 방지 (credentials_enable_service=False, password_manager_enabled=False)
    """
    default_dir = os.path.join(user_data_dir, "Default")
    os.makedirs(default_dir, exist_ok=True)
    prefs_path = os.path.join(default_dir, "Preferences")

    prefs = {}
    if os.path.exists(prefs_path):
        try:
            with open(prefs_path, "r", encoding="utf-8") as f:
                prefs = json.load(f) or {}
        except Exception:
            prefs = {}

    prefs["credentials_enable_service"] = False
    profile = prefs.setdefault("profile", {})
    if isinstance(profile, dict):
        profile["password_manager_enabled"] = False
        profile["exit_type"] = "Normal"
        profile["exited_cleanly"] = True

    try:
        with open(prefs_path, "w", encoding="utf-8") as f:
            json.dump(prefs, f, ensure_ascii=False)
    except Exception:
        pass


def _match_chrome_bubble_kind(text_blob: str) -> Optional[str]:
    """문자열에서 Chrome 브라우저 우측 상단 버블('페이지 복구' / '비밀번호 저장') 유형을 판별합니다."""
    lowered = (text_blob or "").lower()
    if any(k in lowered for k in ("복구", "올바르게 종료", "restore pages", "didn't shut down")):
        return "restore"
    if any(k in lowered for k in ("비밀번호 저장", "비밀번호를 저장", "암호 저장", "암호를 저장", "save password")):
        return "save_password"
    return None


def _click_bubble_dismiss_button(container, kind: str, popup_hwnd: Optional[int] = None) -> bool:
    """Chrome 버블 내부의 취소/사용 안 함/닫기(X) 버튼을 찾아 클릭합니다."""
    import win32gui

    if kind == "save_password":
        preferred = (
            "사용 안 함",
            "저장 안 함",
            "안 함",
            "안함",
            "취소",
            "닫기",
            "never",
            "no thanks",
            "cancel",
            "close",
        )
        forbidden = ("저장", "save")
    else:
        preferred = ("닫기", "취소", "아니요", "close", "cancel", "no")
        forbidden = ("복구", "restore")

    try:
        buttons = container.descendants(control_type="Button")
    except Exception:
        buttons = []

    target_btn = None
    # 1차: 정확 일치 우선
    for pref in preferred:
        for b in buttons:
            b_name = (b.element_info.name or "").strip().lower()
            if b_name == pref:
                target_btn = b
                break
        if target_btn is not None:
            break

    # 2차: 부분 일치 (저장/복구 등 긍정 액션 버튼 제외)
    if target_btn is None:
        for pref in preferred:
            for b in buttons:
                b_name = (b.element_info.name or "").strip().lower()
                if not b_name:
                    continue
                if any(f == b_name or (f in b_name and "안" not in b_name and "never" not in b_name) for f in forbidden):
                    continue
                if pref in b_name:
                    target_btn = b
                    break
            if target_btn is not None:
                break

    if target_btn is not None:
        btn_label = (target_btn.element_info.name or "").strip()
        print(f">>> [Chrome] '{kind}' 팝업 닫기 버튼 클릭: '{btn_label}'")
        try:
            target_btn.invoke()
            return True
        except Exception:
            try:
                target_btn.click_input()
                return True
            except Exception:
                pass

    # 3차: 독립 팝업 창인 경우 WM_CLOSE 또는 우측 상단 X 버튼으로 안전 닫기
    if popup_hwnd is not None and win32gui.IsWindow(popup_hwnd):
        if buttons:
            safe_btns = [
                b for b in buttons
                if not any(f in (b.element_info.name or "").strip().lower() for f in forbidden)
            ]
            if safe_btns:
                x_btn = max(safe_btns, key=lambda b: b.rectangle().right)
                try:
                    x_btn.invoke()
                    return True
                except Exception:
                    try:
                        x_btn.click_input()
                        return True
                    except Exception:
                        pass
        try:
            win32gui.PostMessage(popup_hwnd, win32con.WM_CLOSE, 0, 0)
            return True
        except Exception:
            pass

    return False


def dismiss_chrome_bubbles(port: Optional[int] = None, timeout: float = 1.2) -> int:
    """
    자동화 전용 크롬 창(remote-debugging-port) 우측 상단에 노출되는
    '비밀번호 저장' / '페이지 복구' 브라우저 버블을 UIA로 감지하여 자동으로 닫습니다.
    (사용자의 개인 브라우저는 PID 필터로 완전히 제외합니다.)
    """
    import win32gui
    import win32process
    from pywinauto import Application

    switch_to_user_desktop()
    pids = _get_debug_chrome_pids(port=port)
    if not pids:
        return 0

    dismissed = 0
    deadline = time.time() + max(0.1, timeout)

    while time.time() < deadline:
        chrome_hwnds = []

        def _enum_cb(h, _):
            if win32gui.IsWindowVisible(h) and win32gui.GetClassName(h) == "Chrome_WidgetWin_1":
                _, pid = win32process.GetWindowThreadProcessId(h)
                if pid in pids:
                    chrome_hwnds.append(h)

        win32gui.EnumWindows(_enum_cb, None)
        found_this_round = False

        for hwnd in chrome_hwnds:
            try:
                rect = win32gui.GetWindowRect(hwnd)
                w = rect[2] - rect[0]
                h_len = rect[3] - rect[1]
                title = win32gui.GetWindowText(hwnd) or ""

                app = Application(backend="uia").connect(handle=hwnd)
                win = app.window(handle=hwnd)

                # 케이스 1: 버블 자체가 별도 소형 팝업 Chrome_WidgetWin_1 창으로 뜬 경우
                if w < 700 and h_len < 500:
                    texts = [title]
                    for t in win.descendants(control_type="Text"):
                        if t.element_info.name:
                            texts.append(t.element_info.name)
                    for b in win.descendants(control_type="Button"):
                        if b.element_info.name:
                            texts.append(b.element_info.name)

                    kind = _match_chrome_bubble_kind(" ".join(texts))
                    if kind and _click_bubble_dismiss_button(win, kind, popup_hwnd=hwnd):
                        dismissed += 1
                        found_this_round = True
                        time.sleep(0.3)
                    continue

                # 케이스 2: 메인 브라우저 창 내부의 Dialog / Alert 컨트롤로 뜬 경우
                for ctrl_type in ("Dialog", "Alert"):
                    for dlg in win.descendants(control_type=ctrl_type):
                        texts = [dlg.element_info.name or ""]
                        try:
                            for t in dlg.descendants(control_type="Text"):
                                if t.element_info.name:
                                    texts.append(t.element_info.name)
                            for b in dlg.descendants(control_type="Button"):
                                if b.element_info.name:
                                    texts.append(b.element_info.name)
                        except Exception:
                            pass

                        kind = _match_chrome_bubble_kind(" ".join(texts))
                        if kind and _click_bubble_dismiss_button(dlg, kind):
                            dismissed += 1
                            found_this_round = True
                            time.sleep(0.3)
            except Exception:
                continue

        if found_this_round:
            # 연달아 뜬 두 번째 버블이 없는지 한 번 더 짧게 확인
            time.sleep(0.3)
            continue

        time.sleep(0.3)

    return dismissed


class _ChromeProcessHandle:
    """작업 스케줄러(사용자 대화형 세션)를 통해 실행된 크롬 프로세스 제어 래퍼"""
    def __init__(self, port: int):
        self.port = port

    def terminate(self):
        _stop_debug_chrome(self.port, graceful=True)


def launch_visible_chrome(port: int = 9222) -> _ChromeProcessHandle:
    """
    IDE 서브프로세스의 창 격리(Window Isolation) 한계를 완벽히 우회하여,
    Windows 작업 스케줄러(Interactive User Session)를 통해 사용자의 실제 모니터에
    새 크롬 창을 띄우고 Playwright CDP 연결을 구성합니다.
    """
    import urllib.request
    import win32gui

    switch_to_user_desktop()

    chrome_paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    chrome_exe = None
    for p in chrome_paths:
        if os.path.exists(p):
            chrome_exe = p
            break

    if not chrome_exe:
        raise FileNotFoundError("Chrome 실행 파일을 찾을 수 없습니다.")

    # 1. 기존 동일 디버깅 포트 프로세스 정리 및 프로필 사전 정비
    _stop_debug_chrome(port, graceful=True)
    time.sleep(0.3)

    user_data = os.path.join(r"C:\Temp", f"chrome_psi_{port}")
    os.makedirs(user_data, exist_ok=True)
    _sanitize_chrome_profile(user_data)

    chrome_args = [
        f"--remote-debugging-port={port}",
        f"--user-data-dir={user_data}",
        "--ignore-certificate-errors",
        "--no-first-run",
        "--no-default-browser-check",
        "--hide-crash-restore-bubble",
        "--disable-save-password-bubble",
        "--new-window",
        "--start-maximized",
        "about:blank",
    ]

    def _popen_on_user_desktop() -> None:
        si = subprocess.STARTUPINFO()
        si.lpDesktop = "WinSta0\\Default"
        subprocess.Popen([chrome_exe, *chrome_args], startupinfo=si)

    # 2. PowerShell ScheduledTask(Interactive + AllowStartIfOnBatteries)로
    #    항상 사용자의 실제 모니터 세션('WinSta0\Default')에 실행 (실패 시에만 직접 실행 폴백)
    #    ※ conftest 등에서 스레드 데스크톱만 전환된 경우에도 Popen은 부모 WindowStation을 상속해
    #      화면에 안 보일 수 있으므로, 항상 ScheduledTask를 우선 사용합니다.
    launched_direct = False
    task_name = f"LaunchChromePS_{port}"
    ps_arg_str = " ".join(chrome_args).replace("'", "''")
    ps_exe_str = chrome_exe.replace("'", "''")
    ps_cmd = (
        f"$action = New-ScheduledTaskAction -Execute '{ps_exe_str}' -Argument '{ps_arg_str}'; "
        "$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries; "
        "$uid = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name; "
        "$principal = New-ScheduledTaskPrincipal -UserId $uid -LogonType Interactive; "
        f"Register-ScheduledTask -TaskName '{task_name}' -Action $action -Settings $settings -Principal $principal -Force | Out-Null; "
        f"Start-ScheduledTask -TaskName '{task_name}'"
    )
    r_ps = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_cmd],
        capture_output=True, text=True,
    )
    if r_ps.returncode != 0:
        err_msg = (r_ps.stderr or r_ps.stdout or "").strip()
        print(f">>> [Chrome] 작업 스케줄러 실행 실패({err_msg}), 직접 실행으로 폴백합니다.")
        _popen_on_user_desktop()
        launched_direct = True
    else:
        # Chrome 프로세스가 실제로 뜰 때까지 최대 4초 대기 후 임시 작업 정리
        wait_end = time.time() + 4.0
        while time.time() < wait_end:
            if _get_debug_chrome_pids(port):
                break
            time.sleep(0.3)

    subprocess.run(
        ["powershell", "-NoProfile", "-Command", f"Unregister-ScheduledTask -TaskName '{task_name}' -Confirm:$false -ErrorAction SilentlyContinue"],
        capture_output=True,
    )

    if not launched_direct and not _get_debug_chrome_pids(port):
        print(">>> [Chrome] 작업 스케줄러 실행 후 Chrome 프로세스가 감지되지 않아 직접 실행으로 폴백합니다.")
        _popen_on_user_desktop()

    # 3. CDP 연결 대기 (시스템 프록시 우회)
    no_proxy_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    start = time.time()
    cdp_ready = False
    last_err: Optional[Exception] = None
    while time.time() - start < 15:
        try:
            with no_proxy_opener.open(f"http://127.0.0.1:{port}/json/version", timeout=1) as res:
                if res.status == 200:
                    cdp_ready = True
                    break
        except Exception as e:
            last_err = e
            time.sleep(0.3)

    if not cdp_ready:
        pids = _get_debug_chrome_pids(port)
        raise TimeoutError(
            f"크롬 브라우저 CDP(포트 {port}) 연결에 실패했습니다. "
            f"(감지된 Chrome PID: {pids or '없음'}, 마지막 오류: {last_err})"
        )

    # 4. 사용자 화면 최상위로 활성화 및 혹시 남아있는 브라우저 복구/저장 버블 정리
    win_deadline = time.time() + 3.0
    activated = False
    while time.time() < win_deadline:
        if bring_chrome_to_front(port=port):
            activated = True
            break
        time.sleep(0.2)
    if activated:
        debug_pids = _get_debug_chrome_pids(port)
        def _maximize_cb(h, _):
            if win32gui.IsWindowVisible(h) and win32gui.GetClassName(h) == "Chrome_WidgetWin_1":
                _, pid = win32process.GetWindowThreadProcessId(h)
                if pid in debug_pids:
                    try:
                        win32gui.ShowWindow(h, win32con.SW_MAXIMIZE)
                    except Exception:
                        pass
        try:
            win32gui.EnumWindows(_maximize_cb, None)
        except Exception:
            pass
    dismiss_chrome_bubbles(port=port, timeout=1.0)
    return _ChromeProcessHandle(port)

