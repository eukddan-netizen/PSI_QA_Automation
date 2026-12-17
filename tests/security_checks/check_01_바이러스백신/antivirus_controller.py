"""
보안점검 1번(바이러스 백신 설치 및 실행 여부 점검) 전용 OS / 백신 / Windows 보안 UI 제어기

지원 기능:
- SecurityCenter2(AntivirusProduct) 실시간 상태 조회 및 Polling 대기
- Windows Defender 실시간 보호 ON/OFF 제어 (PowerShell 우선 + Windows 보안 UIA 폴백)
- AhnLab V3 Lite / 알약(ALYac) 설치 여부 탐지, 설치/제거(ensure_installed_suite), 실시간 감시 ON/OFF 제어
- PSI 앱 '조치' 클릭 후 출력되는 'Windows 보안 > 홈' 및 '바이러스 및 위협 방지' UIA 검증
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple

from pywinauto import Desktop

from common.os_utils import query_security_center_products

INSTALLER_DIR = Path(r"C:\Automation_related_files\virus_vaccine")
V3_INSTALLER = INSTALLER_DIR / "V3_Lite_Setup.exe"
ALYAC_INSTALLER = INSTALLER_DIR / "ALYac30 (1).exe"

DEFENDER_NAME = "Windows Defender"
V3_NAME = "AhnLab V3 Lite"
ALYAC_NAME = "알약"


class DefenderTamperProtectedError(RuntimeError):
    """Windows Defender 변조 보호(Tamper Protection) 활성화로 자동 전환이 차단된 경우"""


class AntivirusControlError(RuntimeError):
    """백신 설치/제거 또는 실시간 감시 제어 실패"""


def get_antivirus_state_map(verify_installed: bool = True) -> Dict[str, str]:
    """SecurityCenter2 AntivirusProduct에서 {제품명: 'ON'/'OFF'} 딕셔너리 반환"""
    products = query_security_center_products(
        "AntivirusProduct", verify_installed=verify_installed
    )
    return {p["name"]: p["state"] for p in products}


def get_antivirus_update_map(verify_installed: bool = True) -> Dict[str, str]:
    """SecurityCenter2 AntivirusProduct에서 {제품명: 'UP_TO_DATE'/'OUT_OF_DATE'} 딕셔너리 반환"""
    products = query_security_center_products(
        "AntivirusProduct", verify_installed=verify_installed
    )
    return {p["name"]: p.get("update_state", "UP_TO_DATE") for p in products}


def find_av_update_state(
    name_keyword: str,
    update_map: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    """제품명 부분 문자열(대소문자 무시)로 현재 업데이트 상태('UP_TO_DATE'/'OUT_OF_DATE') 조회 (미설치 시 None)"""
    umap = update_map if update_map is not None else get_antivirus_update_map()
    kw = name_keyword.lower()
    for name, ustate in umap.items():
        if kw in name.lower():
            return ustate
    return None


def wait_for_av_update_state(
    name_keyword: str,
    expected_state: str,
    timeout: float = 120.0,
    interval: float = 1.0,
) -> Dict[str, str]:
    """
    SecurityCenter2(AntivirusProduct)에서 특정 백신의 업데이트 상태가
    기대값('UP_TO_DATE' 또는 'OUT_OF_DATE')이 될 때까지 폴링 대기합니다.
    """
    deadline = time.time() + timeout
    last_map: Dict[str, str] = {}
    while time.time() < deadline:
        last_map = get_antivirus_update_map(verify_installed=True)
        cur = find_av_update_state(name_keyword, last_map)
        if cur == expected_state:
            return last_map
        time.sleep(interval)
    raise TimeoutError(
        f"SecurityCenter2 백신 업데이트 상태 대기 시간 초과: target={name_keyword!r}, "
        f"expected={expected_state!r}, actual_map={last_map}"
    )


def find_av_state(name_keyword: str, state_map: Optional[Dict[str, str]] = None) -> Optional[str]:
    """제품명 부분 문자열(대소문자 무시)로 현재 ON/OFF 상태 조회 (미설치 시 None)"""
    smap = state_map if state_map is not None else get_antivirus_state_map()
    kw = name_keyword.lower()
    for name, state in smap.items():
        if kw in name.lower():
            return state
    return None


def wait_for_av_state(
    name_keyword: str,
    expected_state: Optional[str],
    timeout: float = 20.0,
    interval: float = 0.5,
) -> Dict[str, str]:
    """
    SecurityCenter2(AntivirusProduct)에서 특정 백신이 기대 상태('ON', 'OFF', 또는 None=미설치)가
    될 때까지 폴링 대기합니다.
    """
    deadline = time.time() + timeout
    last_map: Dict[str, str] = {}
    while time.time() < deadline:
        last_map = get_antivirus_state_map(verify_installed=True)
        cur = find_av_state(name_keyword, last_map)
        if cur == expected_state:
            return last_map
        time.sleep(interval)
    raise TimeoutError(
        f"SecurityCenter2 백신 상태 대기 시간 초과: target={name_keyword!r}, "
        f"expected={expected_state!r}, actual_map={last_map}"
    )


def get_defender_mp_status() -> Dict[str, Optional[bool]]:
    """Get-MpComputerStatus로 Windows Defender 실시간 보호 및 변조 보호 상태 조회"""
    ps_cmd = (
        "Get-MpComputerStatus "
        "| Select-Object AntivirusEnabled, RealTimeProtectionEnabled, IsTamperProtected "
        "| ConvertTo-Json -Compress"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_cmd],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return {"enabled": None, "realtime": None, "tamper": None}
    data = json.loads(res.stdout.strip())
    return {
        "enabled": data.get("AntivirusEnabled"),
        "realtime": data.get("RealTimeProtectionEnabled"),
        "tamper": data.get("IsTamperProtected"),
    }


def _find_uninstall_entry(keywords: Tuple[str, ...]) -> Optional[Dict[str, str]]:
    """Windows 레지스트리 Uninstall 키에서 지정 키워드와 일치하는 프로그램 정보 조회"""
    pattern = "|".join(keywords)
    ps_cmd = (
        "Get-ItemProperty "
        "HKLM:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*, "
        "HKLM:\\Software\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\* "
        "-ErrorAction SilentlyContinue "
        f"| Where-Object {{ $_.DisplayName -match '{pattern}' }} "
        "| Select-Object DisplayName, UninstallString, QuietUninstallString "
        "| ConvertTo-Json -Compress"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_cmd],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return None
    data = json.loads(res.stdout.strip())
    if isinstance(data, list):
        return data[0] if data else None
    return data if isinstance(data, dict) else None


def is_v3_installed() -> bool:
    """AhnLab V3 Lite 설치 여부 확인"""
    if find_av_state("V3") is not None:
        return True
    return _find_uninstall_entry(("AhnLab V3 Lite", "V3 Lite")) is not None


def is_alyac_installed() -> bool:
    """알약(ALYac) 설치 여부 확인"""
    if find_av_state("알약") is not None or find_av_state("ALYac") is not None:
        return True
    return _find_uninstall_entry(("알약", "ALYac")) is not None


# ---------------------------------------------------------------------------
# Windows 보안 (SecHealthUI) 창 제어 유틸
# ---------------------------------------------------------------------------

def find_windows_security_window(timeout: float = 10.0):
    """열려 있는 'Windows 보안' UIA 윈도우 탐색 및 대기"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        for win in Desktop(backend="uia").windows():
            try:
                title = (win.window_text() or "").strip()
                if "Windows 보안" in title or "Windows Security" in title:
                    return win
            except Exception:
                continue
        time.sleep(0.25)
    return None


def close_windows_security_windows(wait_timeout: float = 3.0) -> None:
    """열려 있는 'Windows 보안' 창을 모두 닫고 실제로 사라질 때까지 짧게 대기"""
    closed_any = False
    for win in Desktop(backend="uia").windows():
        try:
            title = (win.window_text() or "").strip()
            if "Windows 보안" in title or "Windows Security" in title:
                win.close()
                closed_any = True
        except Exception:
            pass

    if not closed_any or wait_timeout <= 0:
        return

    deadline = time.time() + wait_timeout
    while time.time() < deadline:
        still_open = False
        for win in Desktop(backend="uia").windows():
            try:
                title = (win.window_text() or "").strip()
                if "Windows 보안" in title or "Windows Security" in title:
                    still_open = True
                    break
            except Exception:
                continue
        if not still_open:
            return
        time.sleep(0.2)


def _click_uia_control(ctrl) -> None:
    """UIA 컨트롤 클릭 (invoke -> select -> click_input 순으로 시도)"""
    try:
        ctrl.invoke()
        return
    except Exception:
        pass
    try:
        ctrl.select()
        return
    except Exception:
        pass
    ctrl.click_input()


def set_defender_realtime(enabled: bool, timeout: float = 15.0) -> None:
    """
    Windows Defender 실시간 보호 ON/OFF 제어.
    1) Tamper Protection이 꺼져 있으면 PowerShell Set-MpPreference로 즉시 반영
    2) Tamper Protection이 켜져 있으면 Windows 보안 UIA 토글 시도 후 차단 시 DefenderTamperProtectedError 발생
    """
    expected_str = "ON" if enabled else "OFF"
    mp = get_defender_mp_status()
    if mp.get("realtime") is enabled:
        cur_sc = find_av_state(DEFENDER_NAME)
        if cur_sc == expected_str:
            print(f">>> [Defender] 이미 실시간 보호 {expected_str} 상태 -> 스킵")
            return

    if not mp.get("tamper"):
        disable_flag = "$false" if enabled else "$true"
        print(f">>> [Defender] PowerShell Set-MpPreference -DisableRealtimeMonitoring {disable_flag}")
        res = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"Set-MpPreference -DisableRealtimeMonitoring {disable_flag}",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if res.returncode == 0:
            deadline = time.time() + timeout
            while time.time() < deadline:
                cur_mp = get_defender_mp_status()
                if cur_mp.get("realtime") is enabled:
                    wait_for_av_state(DEFENDER_NAME, expected_str, timeout=max(5.0, deadline - time.time()))
                    return
                time.sleep(0.3)
            raise TimeoutError(f"Defender 실시간 보호 {expected_str} 반영 시간 초과")
        err_msg = res.stderr.strip() or res.stdout.strip()
        # 0x800106ba: 타사 백신(알약 등)으로 WinDefend 서비스가 중지(스누즈)된 상태 -> Windows 보안 UIA 폴백
        if "0x800106ba" not in err_msg:
            raise AntivirusControlError(f"Set-MpPreference 실패: {err_msg}")
        print(">>> [Defender] WinDefend 서비스 스누즈 상태(0x800106ba) 감지 -> Windows 보안 UIA로 전환 시도")

    # Tamper Protection 활성화 또는 WinDefend 스누즈(0x800106ba) 상태: Windows 보안 UIA 토글 시도
    print(">>> [Defender] Windows 보안 UIA로 실시간 보호 전환 시도")
    close_windows_security_windows()
    os.startfile("windowsdefender://threat" if enabled else "windowsdefender://threatsettings")
    win = find_windows_security_window(timeout=10.0)
    if win is None:
        raise DefenderTamperProtectedError(
            "Windows Defender 변조 보호(Tamper Protection)가 켜져 있으며 Windows 보안 창을 열 수 없습니다."
        )
    try:
        # enabled=True이고 WinDefend가 스누즈 상태였다면 '바이러스 및 위협 방지' 화면의 '켜기'/'다시 시작' 버튼 먼저 확인
        if enabled:
            wake_deadline = time.time() + 5.0
            while time.time() < wake_deadline:
                if find_av_state(DEFENDER_NAME) == "ON":
                    return
                for btn in win.descendants(control_type="Button"):
                    nm = (btn.element_info.name or "").strip()
                    if nm in ("켜기", "지금 다시 시작", "다시 시작") and btn.is_enabled():
                        print(f">>> [Defender] Windows 보안 '{nm}' 버튼 클릭")
                        _click_uia_control(btn)
                        time.sleep(1.5)
                        break
                if find_av_state(DEFENDER_NAME) == "ON":
                    return
                # 설정 관리 링크가 있으면 클릭해 실시간 보호 토글 화면으로 진입
                for lnk in win.descendants(control_type="Hyperlink"):
                    if (lnk.element_info.name or "").strip() == "설정 관리":
                        _click_uia_control(lnk)
                        time.sleep(1.0)
                        break
                break

        toggle = None
        deadline = time.time() + 8.0
        while time.time() < deadline:
            if find_av_state(DEFENDER_NAME) == expected_str:
                return
            for btn in win.descendants(control_type="Button"):
                nm = (btn.element_info.name or "").strip()
                aid = btn.element_info.automation_id or ""
                if nm == "실시간 보호 기능" and aid == "settingToggle":
                    toggle = btn
                    break
            if toggle is not None:
                break
            time.sleep(0.3)

        if toggle is None:
            if find_av_state(DEFENDER_NAME) == expected_str:
                return
            raise DefenderTamperProtectedError(
                "Windows 보안 > 바이러스 및 위협 방지 설정에서 '실시간 보호 기능' 토글을 찾을 수 없습니다."
            )

        desired_state = 1 if enabled else 0
        if toggle.get_toggle_state() != desired_state:
            print(
                f">>> [Defender] '실시간 보호 기능' 토글 전환 시도 ({'ON' if enabled else 'OFF'}). "
                "UAC(사용자 계정 컨트롤) 창이 뜨면 '예'를 승인해 주세요 (최대 20초 대기)..."
            )
            try:
                toggle.toggle()
            except Exception:
                toggle.click_input()
            wait_end = time.time() + 20.0
            while time.time() < wait_end:
                try:
                    if toggle.get_toggle_state() == desired_state:
                        break
                except Exception:
                    pass
                if find_av_state(DEFENDER_NAME) == expected_str:
                    break
                time.sleep(0.35)

        cur_toggle = None
        try:
            cur_toggle = toggle.get_toggle_state()
        except Exception:
            pass
        if cur_toggle != desired_state and find_av_state(DEFENDER_NAME) != expected_str:
            raise DefenderTamperProtectedError(
                "Windows Defender 변조 보호(Tamper Protection) 및 UAC 보안 데스크톱으로 인해 "
                "실시간 보호 자동 전환이 차단되었습니다. "
                "완전 무인 실행을 원하시면 'Windows 보안 > 바이러스 및 위협 방지 설정 > 변조 보호'를 꺼주세요."
            )
        try:
            wait_for_av_state(DEFENDER_NAME, expected_str, timeout=timeout)
        except TimeoutError as exc:
            raise DefenderTamperProtectedError(
                "Windows Defender 변조 보호(Tamper Protection)로 인해 실시간 보호 상태 변경이 반영되지 않았습니다. "
                "완전 무인 실행을 원하시면 'Windows 보안 > 바이러스 및 위협 방지 설정 > 변조 보호'를 꺼주세요."
            ) from exc
    finally:
        close_windows_security_windows()


def inspect_windows_security_after_remediate(
    enter_threat_page: bool = False,
    wait_defender_auto_on: float = 0.0,
    action: Optional[str] = None,
    close_after: bool = True,
    timeout: float = 10.0,
) -> Dict[str, Any]:
    """
    PSI 앱에서 '조치' 버튼 클릭 후 열린 'Windows 보안' 창을 UIA로 검증합니다.

    Args:
        enter_threat_page: True이면 좌측/대시보드 '바이러스 및 위협 방지' 화면으로 진입해 항목 분석
        wait_defender_auto_on: >0이면 해당 초 동안 OS 폴백으로 Defender가 자동 ON되는지 폴링 확인
        action: None | 'defender_on' | 'v3_on'
        close_after: 검증 완료 후 Windows 보안 창 닫기 여부

    Returns:
        {
            "window_found": bool,
            "is_home_screen": bool,
            "has_v3_entry": bool,
            "has_defender_manage_settings": bool,
            "defender_auto_enabled": bool,
            "visible_texts": List[str],
        }
    """
    win = find_windows_security_window(timeout=timeout)
    if win is None:
        return {
            "window_found": False,
            "is_home_screen": False,
            "has_v3_entry": False,
            "has_defender_manage_settings": False,
            "defender_auto_enabled": False,
            "visible_texts": [],
        }

    result: Dict[str, Any] = {
        "window_found": True,
        "is_home_screen": False,
        "has_v3_entry": False,
        "has_defender_manage_settings": False,
        "defender_auto_enabled": False,
        "visible_texts": [],
    }

    try:
        # 1) Windows 보안 > 홈 화면 출력 확인 (DashboardTileTitle 존재 여부)
        deadline = time.time() + 5.0
        while time.time() < deadline:
            tiles = [
                (d.element_info.name or "").strip()
                for d in win.descendants(control_type="Text")
                if (d.element_info.automation_id or "") == "DashboardTileTitle"
            ]
            if any("바이러스 및 위협 방지" in t for t in tiles):
                result["is_home_screen"] = True
                break
            time.sleep(0.25)

        # 2) 알약 단독 분기 ①/②: 조치 클릭 직후 OS 폴백으로 Defender가 자동 ON 되는지 확인
        if wait_defender_auto_on > 0:
            poll_end = time.time() + wait_defender_auto_on
            while time.time() < poll_end:
                if find_av_state(DEFENDER_NAME) == "ON":
                    result["defender_auto_enabled"] = True
                    break
                time.sleep(0.4)
        else:
            result["defender_auto_enabled"] = find_av_state(DEFENDER_NAME) == "ON"

        # 3) 바이러스 및 위협 방지 페이지 진입 및 항목 분석
        if enter_threat_page or action in ("defender_on", "v3_on"):
            nav_item = None
            for item in win.descendants(control_type="ListItem"):
                nm = (item.element_info.name or "").strip()
                if nm == "바이러스 및 위협 방지":
                    nav_item = item
                    break
            if nav_item is not None:
                _click_uia_control(nav_item)
                time.sleep(1.0)

            texts: List[str] = []
            buttons: List[Any] = []
            load_deadline = time.time() + 5.0
            while time.time() < load_deadline:
                texts = []
                buttons = []
                for d in win.descendants():
                    ct = d.element_info.control_type
                    nm = (d.element_info.name or "").strip()
                    if not nm:
                        continue
                    if ct in ("Text", "Button", "Hyperlink"):
                        texts.append(nm)
                    if ct in ("Button", "Hyperlink"):
                        buttons.append(d)
                if any("V3" in t or "AhnLab" in t or "설정 관리" in t or t in ("앱 열기", "켜기") for t in texts):
                    break
                time.sleep(0.3)

            result["visible_texts"] = texts
            result["has_v3_entry"] = any("V3" in t or "AhnLab" in t for t in texts)
            result["has_defender_manage_settings"] = any("설정 관리" in t for t in texts)

            if action == "v3_on":
                clicked_v3 = False
                for btn in buttons:
                    nm = (btn.element_info.name or "").strip()
                    if nm in ("켜기", "앱 열기", "AhnLab V3 Lite 열기"):
                        _click_uia_control(btn)
                        clicked_v3 = True
                        break
                if clicked_v3:
                    try:
                        wait_for_av_state(V3_NAME, "ON", timeout=15.0)
                    except TimeoutError:
                        # 모달만 열린 경우 V3 제어기로 마무리
                        set_v3_realtime(True, timeout=15.0)
                else:
                    set_v3_realtime(True, timeout=15.0)
            elif action == "defender_on":
                set_defender_realtime(True, timeout=15.0)

        return result
    finally:
        if close_after:
            close_windows_security_windows()


# ---------------------------------------------------------------------------
# V3 Lite / 알약(ALYac) 설치 · 제거 · 실시간 감시 제어
# ---------------------------------------------------------------------------

def _is_system_titlebar_button(btn) -> bool:
    """창 우측 상단 최소화/최대화/닫기(X) 시스템 버튼 여부 판별"""
    try:
        aid = (btn.element_info.automation_id or "").strip().lower()
        name = (btn.element_info.name or "").strip()
        if aid in ("close", "minimize", "maximize", "minimize-restore"):
            return True
        if name in ("닫기", "최소화", "최대화", "복원", "Close", "Minimize", "Maximize"):
            return True
    except Exception:
        pass
    return False


def _dismiss_cancel_confirm_dialog_if_present() -> bool:
    """실수로 '설치 종료 / 설치를 취소하시겠습니까?' 팝업이 뜬 경우 '아니요'를 눌러 복귀"""
    for win in Desktop(backend="uia").windows():
        try:
            title = (win.window_text() or "").strip()
            if "설치 종료" in title or "설치 취소" in title:
                for btn in win.descendants(control_type="Button"):
                    bname = (btn.element_info.name or "").strip()
                    if "아니요" in bname or bname.lower().startswith("no"):
                        print(f">>> [설치 마법사] '{title}' 취소 확인 팝업 감지 -> '{bname}' 클릭")
                        _click_uia_control(btn)
                        time.sleep(0.5)
                        return True
        except Exception:
            continue
    return False


def _close_browser_tab_by_keyword(win, keyword: str = "V3 365 클리닉") -> bool:
    """
    브라우저 창 전체를 닫지 않고(사용자 테스트 웹 콘솔 등 다른 탭 보호),
    특정 키워드가 포함된 단일 탭만 안전하게 닫습니다.
    """
    from core.desktop_utils import bring_window_to_front

    protected_keywords = ("PSI QA", "localhost", "127.0.0.1", "TA-PRS")

    # 1차: UIA TabItem에서 해당 탭의 닫기(X) 버튼을 직접 찾아 클릭 (창 전체 종료 절대 금지)
    try:
        for tab in win.descendants(control_type="TabItem"):
            tname = (tab.element_info.name or "").strip()
            if not tname or keyword not in tname:
                continue
            if any(pk.lower() in tname.lower() for pk in protected_keywords):
                continue
            for btn in tab.descendants(control_type="Button"):
                bname = (btn.element_info.name or "").strip()
                if any(k in bname for k in ("닫기", "Close")):
                    print(f">>> [V3 정리] 브라우저 단일 탭 닫기 버튼 클릭: {tname!r}")
                    try:
                        btn.invoke()
                    except Exception:
                        _click_uia_control(btn)
                    time.sleep(0.4)
                    return True
    except Exception:
        pass

    # 2차: 활성 탭 제목이 정확히 keyword이고 보호 대상 탭이 아닐 때만 Ctrl+W로 현재 탭 1개만 닫기
    try:
        cur_title = (win.window_text() or "").strip()
        if keyword not in cur_title or any(pk.lower() in cur_title.lower() for pk in protected_keywords):
            return False
        bring_window_to_front(win.handle)
        time.sleep(0.25)
        cur_title_after = (win.window_text() or "").strip()
        if keyword not in cur_title_after or any(pk.lower() in cur_title_after.lower() for pk in protected_keywords):
            return False
        print(f">>> [V3 정리] 브라우저 단일 탭 Ctrl+W 닫기: {cur_title_after!r}")
        win.type_keys("^w")
        time.sleep(0.4)
        return True
    except Exception:
        return False


def close_alyac_main_window(timeout: float = 5.0) -> bool:
    """
    화면에 떠 있는 알약 메인 창('ALYac' / AYMain.exe)만 안전하게 닫아 트레이로 정리합니다.
    - 트레이 에이전트(AYAgent)는 종료하지 않으므로 실시간 감시 상태에는 영향을 주지 않습니다.
    - '알약 제거하기' 등 설치/제거 마법사 창은 건드리지 않습니다.
    """
    import win32con
    import win32gui

    closed_any = False
    deadline = time.time() + timeout
    while time.time() < deadline:
        found = False
        for win in Desktop(backend="uia").windows():
            try:
                title = (win.window_text() or "").strip()
                if title not in ("ALYac", "알약"):
                    continue
                if not win32gui.IsWindowVisible(win.handle):
                    continue
                found = True
                closed_any = True
                # 1차: WM_CLOSE / win.close()
                try:
                    win.close()
                except Exception:
                    try:
                        win32gui.PostMessage(win.handle, win32con.WM_CLOSE, 0, 0)
                    except Exception:
                        pass
                time.sleep(0.4)
                # 2차: 여전히 열려 있으면 SC_CLOSE 및 우상단 X 버튼 클릭 시도
                if win32gui.IsWindow(win.handle) and win32gui.IsWindowVisible(win.handle):
                    try:
                        win32gui.PostMessage(win.handle, win32con.WM_SYSCOMMAND, win32con.SC_CLOSE, 0)
                        time.sleep(0.3)
                    except Exception:
                        pass
                if win32gui.IsWindow(win.handle) and win32gui.IsWindowVisible(win.handle):
                    try:
                        wrect = win.rectangle()
                        top_right_btns = []
                        for b in win.descendants(control_type="Button"):
                            br = b.rectangle()
                            if (
                                br.width() > 0
                                and br.height() > 0
                                and br.top <= wrect.top + 60
                                and br.right >= wrect.right - 60
                            ):
                                top_right_btns.append((br.right, b))
                        if top_right_btns:
                            top_right_btns.sort(key=lambda x: x[0])
                            x_btn = top_right_btns[-1][1]
                            win32gui.PostMessage(x_btn.handle, win32con.BM_CLICK, 0, 0)
                            time.sleep(0.4)
                    except Exception:
                        pass
            except Exception:
                continue
        if not found:
            break
        time.sleep(0.3)
    if closed_any:
        print(">>> [알약] 메인 창('ALYac') 닫기 정리 완료")
    return closed_any


def dismiss_v3_popups_and_browser() -> int:
    """
    V3 Lite / 알약 설치·실행·제거 중 수시로 뜨는 부가 창들을 자동으로 정리합니다:
    1) 'V3 365 클리닉' 웹사이트가 열린 브라우저 탭만 닫기 (창 전체 win.close() 금지 -> 테스트 웹 콘솔 보호)
    2) 'popup - AhnLab V3 Lite'('알림'): '쇼핑 즐겨찾기 설정'(APP_CHECKBOX2) 체크 해제(toggle=0 검증) 후 'APP_BUTTON_CLOSE'(X) 클릭
    3) 우측 하단 '스마트 검사 사용 안내' 등 알림 팝업: '지금 다시 시작' 대신 '닫기' 클릭
    4) '알약 제거하기' 재시작 확인 모달(Edit 없음 + 버튼 2개): 우측 '취소' 버튼 BM_CLICK
    """
    import win32con
    import win32gui
    from core.desktop_utils import bring_window_to_front

    closed_count = 0
    for win in Desktop(backend="uia").windows():
        try:
            title = (win.window_text() or "").strip()
            if not title:
                continue

            # 1) V3 365 클리닉 웹사이트 브라우저 탭만 닫기 (비활성 탭 포함, 사용자 웹 콘솔 보호)
            if any(b in title for b in ("V3 365 클리닉", "Edge", "Chrome", "Whale")):
                if _close_browser_tab_by_keyword(win, "V3 365 클리닉"):
                    closed_count += 1
                if "V3 365 클리닉" in title:
                    continue

            # 2) '알약 제거하기' 재시작 확인 모달 (제거 완료 상태이거나 '재시작' 문구 포함 시 우측 '취소' 클릭)
            if "알약 제거하기" in title:
                win_texts = [
                    (t.element_info.name or "").strip()
                    for t in win.descendants(control_type="Text")
                    if t.element_info.name
                ]
                has_edit = len(list(win.descendants(control_type="Edit"))) > 0
                is_reboot = any("재시작" in t for t in win_texts) or (not has_edit and not is_alyac_installed())
                if is_reboot:
                    action_btns = []
                    for b in win.descendants(control_type="Button"):
                        r = b.rectangle()
                        if r.width() >= 45 and r.height() >= 25:
                            action_btns.append((r.left, b))
                    action_btns.sort(key=lambda x: x[0])
                    if len(action_btns) >= 2:
                        cancel_btn = action_btns[-1][1]
                        print(">>> [알약 정리] '알약 제거하기' 재시작 모달 -> 우측 '취소' 클릭")
                        win32gui.PostMessage(cancel_btn.handle, win32con.BM_CLICK, 0, 0)
                        time.sleep(0.5)
                        closed_count += 1
                continue

            # 3) V3 부가 알림/팝업 창 처리 (메인 창 width>=700 및 설치/제거 마법사 제외)
            if "AhnLab V3 Lite" in title or title == "알림":
                if "설치" in title or "제거" in title:
                    continue
                rect = win.rectangle()
                is_main_v3 = title == "AhnLab V3 Lite" and rect.width() >= 700 and rect.height() >= 550
                if is_main_v3:
                    continue

                bring_window_to_front(win.handle)
                time.sleep(0.3)

                # 쇼핑 즐겨찾기 설정(APP_CHECKBOX2) 등 체크박스가 있으면 click_input()으로 확실히 해제
                has_shopping_cb = False
                for cb in win.descendants(control_type="CheckBox"):
                    cb_name = (cb.element_info.name or "").strip()
                    cb_aid = (cb.element_info.automation_id or "").strip()
                    if cb_aid == "APP_CHECKBOX2" or any(k in cb_name for k in ("쇼핑", "즐겨찾기", "바로가기")):
                        has_shopping_cb = True
                        try:
                            if cb.get_toggle_state() == 1:
                                print(f">>> [V3 정리] 체크박스 해제: {cb_name!r} (aid={cb_aid!r})")
                                cb.click_input()
                                time.sleep(0.35)
                                if cb.get_toggle_state() == 1:
                                    cb.toggle()
                                    time.sleep(0.25)
                        except Exception:
                            pass

                # 'APP_BUTTON_CLOSE'(X) 또는 '닫기' 버튼을 click_input()으로 확실히 클릭
                clicked_close = False
                for btn in win.descendants(control_type="Button"):
                    bname = (btn.element_info.name or "").strip()
                    baid = (btn.element_info.automation_id or "").strip()
                    if baid == "APP_BUTTON_CLOSE" or (bname == "닫기" and btn.is_enabled()):
                        print(f">>> [V3 정리] 팝업 '{title}' -> '{bname or baid}' 클릭")
                        try:
                            btn.click_input()
                        except Exception:
                            _click_uia_control(btn)
                        time.sleep(0.4)
                        clicked_close = True
                        break

                if not clicked_close:
                    try:
                        win.close()
                        clicked_close = True
                    except Exception:
                        pass
                if clicked_close:
                    closed_count += 1
        except Exception:
            continue
    return closed_count


def _drive_wizard_until_exit(
    proc: subprocess.Popen,
    window_keywords: Tuple[str, ...],
    advance_buttons: Tuple[str, ...],
    finish_buttons: Tuple[str, ...],
    timeout: float = 240.0,
    uncheck_keywords: Tuple[str, ...] = ("쇼핑", "즐겨찾기", "바로가기", "제휴", "시작페이지"),
    cleanup_v3_popups: bool = False,
) -> None:
    """
    설치/제거 마법사 창이 종료될 때까지 동의/다음/설치/완료 버튼을 순차 클릭합니다.
    - 창 타이틀바의 X/'닫기' 버튼과 '취소'/'아니요'/'뒤로'/'지금 다시 시작' 버튼은 절대 클릭하지 않음
    - '쇼핑 바로가기' 등 제휴/옵션 체크박스는 반드시 체크 해제 후 진행
    """
    from core.desktop_utils import bring_window_to_front

    forbidden_exact = {
        "닫기", "취소", "아니요", "아니오", "이전", "< 뒤로", "뒤로",
        "최소화", "최대화", "Close", "Cancel", "지금 다시 시작", "자세히 보기", "찾아보기...",
    }
    start_ts = time.time()
    deadline = start_ts + timeout
    last_popup_cleanup_ts = 0.0
    last_progress_log_ts = start_ts

    while time.time() < deadline:
        now = time.time()
        if cleanup_v3_popups and (now - last_popup_cleanup_ts >= 3.0):
            dismiss_v3_popups_and_browser()
            last_popup_cleanup_ts = now

        if proc.poll() is not None:
            return
        if _dismiss_cancel_confirm_dialog_if_present():
            continue

        matched_title = None
        acted = False
        for win in Desktop(backend="uia").windows():
            try:
                title = (win.window_text() or "").strip()
                if not any(kw.lower() in title.lower() for kw in window_keywords):
                    continue
                if "설치 종료" in title or "취소" in title or "V3 365 클리닉" in title:
                    continue
                matched_title = title

                # 단일 UIA 순회로 CheckBox/Button 수집 (설치 중 과도한 UIA 폴링 부하 감소)
                checkboxes = []
                buttons = []
                for ctrl in win.descendants():
                    try:
                        ct = ctrl.element_info.control_type
                        if ct == "CheckBox":
                            checkboxes.append(ctrl)
                        elif ct == "Button":
                            buttons.append(ctrl)
                    except Exception:
                        continue

                # 1) 제휴/쇼핑 바로가기 체크박스 반드시 해제 + 약관 동의 체크박스 체크
                for cb in checkboxes:
                    cb_name = (cb.element_info.name or "").strip()
                    if any(k in cb_name for k in uncheck_keywords):
                        try:
                            if cb.get_toggle_state() == 1:
                                print(f">>> [마법사] 제휴/쇼핑 체크박스 해제: {cb_name!r}")
                                try:
                                    cb.toggle()
                                except Exception:
                                    cb.click_input()
                                time.sleep(0.25)
                                if cb.get_toggle_state() == 1:
                                    bring_window_to_front(win.handle)
                                    cb.click_input()
                                    time.sleep(0.25)
                                acted = True
                        except Exception:
                            pass
                    elif any(k in cb_name for k in ("동의", "약관", "사용권")):
                        try:
                            if cb.get_toggle_state() == 0:
                                print(f">>> [마법사] 약관 동의 체크: {cb_name!r}")
                                try:
                                    cb.toggle()
                                except Exception:
                                    cb.click_input()
                                time.sleep(0.2)
                                acted = True
                        except Exception:
                            pass

                # 2) 설치/제거 완료 버튼 탐색 (타이틀바 X/'닫기' 버튼 제외)
                clicked = False
                for btn in buttons:
                    if _is_system_titlebar_button(btn):
                        continue
                    bname = (btn.element_info.name or "").strip()
                    if not bname or bname in forbidden_exact or not btn.is_enabled():
                        continue
                    if any(fb == bname or fb in bname for fb in finish_buttons):
                        print(f">>> [마법사] '{title}' 완료 버튼 클릭: {bname!r}")
                        try:
                            bring_window_to_front(win.handle)
                        except Exception:
                            pass
                        _click_uia_control(btn)
                        clicked = True
                        acted = True
                        time.sleep(0.8)
                        break
                if clicked:
                    continue

                # 3) 진행 버튼 탐색 (확인, 다음 >, 동의(A), 설치 등)
                for btn in buttons:
                    if _is_system_titlebar_button(btn):
                        continue
                    bname = (btn.element_info.name or "").strip()
                    if not bname or bname in forbidden_exact or not btn.is_enabled():
                        continue
                    if any(ab == bname or ab in bname for ab in advance_buttons):
                        print(f">>> [마법사] '{title}' 진행 버튼 클릭: {bname!r}")
                        _click_uia_control(btn)
                        acted = True
                        time.sleep(0.8)
                        break
            except Exception:
                continue

        if acted:
            last_progress_log_ts = time.time()
        elif matched_title and (time.time() - last_progress_log_ts >= 60.0):
            elapsed = int(time.time() - start_ts)
            print(f">>> [마법사] '{matched_title}' 진행 대기 중... (경과 {elapsed}초)")
            last_progress_log_ts = time.time()

        time.sleep(1.5)
    raise TimeoutError(f"설치/제거 마법사 완료 대기 시간 초과: keywords={window_keywords}")


def install_v3(timeout: float = 600.0) -> None:
    """
    AhnLab V3 Lite 가시(GUI) 설치 (이미 설치되어 있으면 스킵).
    - 타사 백신 충돌 경고 팝업('확인'), 약관/ASD 동의, 설치, 쇼핑 바로가기 체크 해제 후 완료 처리
    - 설치 직후 뜨는 우측 하단 안내 팝업('닫기'), '알림' 쇼핑 즐겨찾기 해제 후 X, 'V3 365 클리닉' 브라우저 창 정리
    """
    if is_v3_installed():
        print(">>> [V3] 이미 설치됨 -> 스킵")
        dismiss_v3_popups_and_browser()
        return
    if not V3_INSTALLER.exists():
        raise FileNotFoundError(f"V3 설치 파일이 없습니다: {V3_INSTALLER}")

    # 알약 실시간 감시가 ON인 상태로 V3를 설치하면 실시간 파일 스캔으로 설치가 6분 이상 지연되므로 일시 OFF 후 설치
    alyac_was_on = is_alyac_installed() and find_av_state(ALYAC_NAME) == "ON"
    if alyac_was_on:
        print(">>> [V3] 알약 실시간 감시 충돌/지연 방지를 위해 설치 중 알약 실시간 감시 일시 OFF")
        try:
            set_alyac_realtime(False)
        except Exception as exc:
            print(f">>> [경고] V3 설치 전 알약 일시 OFF 실패(계속 진행): {exc}")

    print(f">>> [V3] 가시(GUI) 설치 시작: {V3_INSTALLER}")
    proc = subprocess.Popen([str(V3_INSTALLER)])
    try:
        _drive_wizard_until_exit(
            proc=proc,
            window_keywords=("AhnLab V3 Lite 설치", "V3 Lite", "AhnLab"),
            advance_buttons=("확인", "예(Y)", "다음", "동의", "설치"),
            finish_buttons=("마침", "완료"),
            timeout=timeout,
            cleanup_v3_popups=True,
        )
    finally:
        if alyac_was_on:
            try:
                set_alyac_realtime(True)
            except Exception as exc:
                print(f">>> [경고] V3 설치 후 알약 실시간 감시 복원 실패: {exc}")

    # 설치 직후 지연되어 뜨는 우측 하단 알림 / 쇼핑 즐겨찾기 팝업 / V3 365 클리닉 웹사이트 탭 정리
    # (find_av_state가 이미 ON이더라도 팝업/웹 탭은 수 초 뒤에 뜨므로 최소 12초간 폴링)
    wait_for_av_state(V3_NAME, "ON", timeout=60.0)
    cleanup_end = time.time() + 12.0
    while time.time() < cleanup_end:
        dismiss_v3_popups_and_browser()
        time.sleep(1.0)
    print(">>> [V3] 설치 및 SecurityCenter2 ON 등록 확인 완료")


def _parse_uninstall_cmd(cmd: str) -> List[str]:
    """
    레지스트리 UninstallString에 따옴표 없이 공백 경로가 포함된 경우
    (예: 'C:\\Program Files\\AhnLab\\V3Lite40\\Uninst.exe -Uninstall') 안전하게 [exe, *args]로 분리합니다.
    """
    import shlex

    raw = (cmd or "").strip()
    if not raw:
        return []
    if raw.startswith('"'):
        return [tok.strip('"') for tok in shlex.split(raw, posix=False) if tok.strip('"')]
    lower = raw.lower()
    exe_idx = lower.find(".exe")
    if exe_idx != -1:
        exe_path = raw[: exe_idx + 4].strip().strip('"')
        rest = raw[exe_idx + 4 :].strip()
        rest_args = [tok.strip('"') for tok in shlex.split(rest, posix=False)] if rest else []
        return [exe_path] + rest_args
    return [tok.strip('"') for tok in shlex.split(raw, posix=False)]


def _launch_uninstall_via_appwiz(program_keyword: str, timeout: float = 15.0) -> None:
    """
    V3 Lite 등 자체 보호로 Uninst.exe 직접 실행이 차단(WinError 5)되는 경우,
    Windows 공식 제어판(control.exe appwiz.cpl / 프로그램 및 기능)에서 해당 항목을 선택해 '제거'를 실행합니다.
    """
    from core.desktop_utils import bring_window_to_front

    print(f">>> [제어판 제거] appwiz.cpl에서 '{program_keyword}' 제거 실행 시도...")
    subprocess.Popen(["control.exe", "appwiz.cpl"])
    win = None
    deadline = time.time() + timeout
    while time.time() < deadline:
        for w in Desktop(backend="uia").windows():
            try:
                if "프로그램 및 기능" in (w.window_text() or ""):
                    win = w
                    break
            except Exception:
                continue
        if win is not None:
            break
        time.sleep(0.4)
    if win is None:
        raise AntivirusControlError("제어판 '프로그램 및 기능'(appwiz.cpl) 창을 열지 못했습니다.")

    try:
        bring_window_to_front(win.handle)
        target_item = None
        list_deadline = time.time() + 12.0
        while time.time() < list_deadline:
            for item in win.descendants(control_type="ListItem"):
                try:
                    nm = (item.element_info.name or "").strip()
                    if program_keyword.lower() in nm.lower():
                        target_item = item
                        break
                except Exception:
                    continue
            if target_item is not None:
                break
            time.sleep(0.5)
        if target_item is None:
            raise AntivirusControlError(f"프로그램 및 기능 목록에서 '{program_keyword}' 항목을 찾지 못했습니다.")

        try:
            target_item.select()
        except Exception:
            target_item.click_input()
        time.sleep(0.5)

        clicked = False
        for btn in win.descendants(control_type="Button"):
            bname = (btn.element_info.name or "").strip()
            if bname in ("제거", "제거/변경", "Uninstall"):
                _click_uia_control(btn)
                clicked = True
                break
        if not clicked:
            target_item.click_input(double=True)
        time.sleep(1.5)
    finally:
        try:
            win.close()
        except Exception:
            pass


def _has_v3_uninstall_window() -> bool:
    """현재 화면에 'AhnLab V3 Lite 제거' 마법사 창이 열려 있는지 확인"""
    import win32gui

    for win in Desktop(backend="uia").windows():
        try:
            title = (win.window_text() or "").strip()
            if "제거" not in title or ("V3" not in title and "AhnLab" not in title):
                continue
            if "popup -" in title.lower() or "V3 365 클리닉" in title:
                continue
            if win32gui.IsWindowVisible(win.handle):
                return True
        except Exception:
            continue
    return False


def uninstall_v3(timeout: float = 240.0) -> None:
    """AhnLab V3 Lite 가시(GUI) 제거 (미설치 상태면 스킵)"""
    if not is_v3_installed():
        print(">>> [V3] 미설치 상태 -> 제거 스킵")
        return

    dismiss_v3_popups_and_browser()

    proc = None
    if _has_v3_uninstall_window():
        print(">>> [V3] 기존 제거 마법사 창 감지 -> 중복 실행 없이 제거 완료 대기 합류")
    else:
        entry = _find_uninstall_entry(("AhnLab V3 Lite", "V3 Lite"))
        if not entry:
            # WSC에만 일시적으로 남아 있는 경우 최대 15초 정리 대기
            wait_end = time.time() + 15.0
            while time.time() < wait_end:
                if not is_v3_installed():
                    print(">>> [V3] 제거 완료 반영 확인 -> 스킵")
                    return
                time.sleep(0.5)
            raise AntivirusControlError("V3 Lite 제거 정보를 레지스트리에서 찾을 수 없습니다.")
        cmd = entry.get("UninstallString") or entry.get("QuietUninstallString")
        if not cmd:
            raise AntivirusControlError(f"V3 Lite UninstallString 비어 있음: {entry}")

        cmd_args = _parse_uninstall_cmd(cmd)
        print(f">>> [V3] 가시(GUI) 제거 시작: {cmd_args}")
        try:
            proc = subprocess.Popen(cmd_args)
        except PermissionError:
            _launch_uninstall_via_appwiz("AhnLab V3 Lite")
            proc = None
        except FileNotFoundError:
            print(
                f">>> [V3] 제거 실행 파일이 이미 삭제됨({cmd_args[0]}) "
                "-> 진행 중인 제거 완료 또는 잔여 등록 정리 대기"
            )
            if not _has_v3_uninstall_window():
                wait_end = time.time() + 15.0
                while time.time() < wait_end:
                    if not is_v3_installed():
                        print(">>> [V3] 미설치(제거 완료) 상태 확인 -> 스킵")
                        return
                    if _has_v3_uninstall_window():
                        break
                    time.sleep(0.5)
                if not _has_v3_uninstall_window():
                    if not is_v3_installed():
                        return
                    # Uninst.exe가 없는데 레지스트리만 잔존한 경우: appwiz.cpl 폴백 시도
                    _launch_uninstall_via_appwiz("AhnLab V3 Lite")
            proc = None

    if proc is not None:
        _drive_wizard_until_exit(
            proc=proc,
            window_keywords=("V3 Lite", "AhnLab", "제거", "삭제"),
            advance_buttons=("제거", "삭제", "다음", "예(Y)", "예", "확인"),
            finish_buttons=("마침", "완료"),
            timeout=timeout,
            cleanup_v3_popups=True,
        )
    else:
        # appwiz.cpl로 실행된 경우, 제거 마법사 창이 완전히 닫히고 SecurityCenter2/레지스트리에서 V3가 제거될 때까지 구동
        # (V3는 파일 삭제 초반에 레지스트리/WSC를 먼저 제거하므로, is_v3_installed()==False만으로 조기 종료하면 안 됨)
        import win32gui

        captcha_notified = False
        start_ts = time.time()
        deadline = start_ts + timeout
        last_progress_log_ts = start_ts
        gone_since: Optional[float] = None
        completed = False

        while time.time() < deadline:
            found_uninstall_win = False
            acted = False
            for win in Desktop(backend="uia").windows():
                try:
                    title = (win.window_text() or "").strip()
                    if "제거" not in title or ("V3" not in title and "AhnLab" not in title):
                        continue
                    if "popup -" in title.lower() or "V3 365 클리닉" in title:
                        continue
                    if not win32gui.IsWindowVisible(win.handle):
                        continue

                    found_uninstall_win = True
                    gone_since = None

                    win_texts = [
                        (t.element_info.name or "").strip()
                        for t in win.descendants(control_type="Text")
                        if t.element_info.name
                    ]
                    # 보안 문자(CAPTCHA) 화면 감지 시 사용자 안내 출력 후 대기
                    if any("보안 문자" in t for t in win_texts):
                        if not captcha_notified:
                            print(
                                "\n>>> [사용자 입력 필요] 'AhnLab V3 Lite 제거' 창에 보안 문자를 입력하고 "
                                "[제거] 버튼을 눌러주세요! (입력 완료까지 대기 중...)\n"
                            )
                            captcha_notified = True
                        continue

                    # 제거 취소 확인 팝업이면 절대 '예'를 누르지 않고 '아니요' 클릭
                    if any("취소" in t for t in win_texts):
                        for btn in win.descendants(control_type="Button"):
                            bname = (btn.element_info.name or "").strip()
                            if "아니요" in bname or bname == "아니오":
                                _click_uia_control(btn)
                                acted = True
                                time.sleep(0.5)
                                break
                        continue

                    for btn in win.descendants(control_type="Button"):
                        if _is_system_titlebar_button(btn):
                            continue
                        bname = (btn.element_info.name or "").strip()
                        if not bname or not btn.is_enabled():
                            continue
                        if bname in ("취소", "아니요", "아니오", "아니요(N)", "닫기", "지금 다시 시작", "< 뒤로"):
                            continue
                        if any(k in bname for k in ("마침", "완료", "제거", "삭제", "다음", "예(Y)", "예", "확인")):
                            print(f">>> [V3 제거 마법사] '{title}' -> {bname!r} 클릭")
                            _click_uia_control(btn)
                            acted = True
                            time.sleep(0.8)
                            break
                except Exception:
                    continue

            if not found_uninstall_win and not is_v3_installed():
                if gone_since is None:
                    gone_since = time.time()
                elif time.time() - gone_since >= 3.0:
                    completed = True
                    break
            else:
                gone_since = None

            if acted:
                last_progress_log_ts = time.time()
            elif found_uninstall_win and (time.time() - last_progress_log_ts >= 30.0):
                elapsed = int(time.time() - start_ts)
                print(f">>> [V3 제거] 파일 삭제/제거 진행 대기 중... (경과 {elapsed}초)")
                last_progress_log_ts = time.time()

            time.sleep(1.0)

        if not completed:
            raise TimeoutError(f"V3 Lite 제거 마법사 완료 대기 시간 초과 ({timeout}초)")

    wait_for_av_state(V3_NAME, None, timeout=60.0)
    # 제거 완료 후 남아 있는 'AhnLab V3 Lite 제거를 끝냈습니다.' -> '확인' 팝업까지 반드시 클릭
    finish_deadline = time.time() + 10.0
    while time.time() < finish_deadline:
        found_finish = False
        for win in Desktop(backend="uia").windows():
            try:
                title = (win.window_text() or "").strip()
                if "제거" in title and ("V3" in title or "AhnLab" in title):
                    found_finish = True
                    for btn in win.descendants(control_type="Button"):
                        if _is_system_titlebar_button(btn):
                            continue
                        bname = (btn.element_info.name or "").strip()
                        if bname in ("확인", "마침", "완료") and btn.is_enabled():
                            print(f">>> [V3 제거 완료] '{title}' -> '{bname}' 클릭")
                            _click_uia_control(btn)
                            time.sleep(0.6)
                            break
            except Exception:
                continue
        if not found_finish:
            break
        time.sleep(0.5)
    time.sleep(1.0)
    dismiss_v3_popups_and_browser()
    print(">>> [V3] 제거 완료")


def install_alyac(timeout: float = 240.0) -> None:
    """
    알약(ALYac 3.0) 설치 (이미 설치되어 있으면 스킵).
    실제 흐름:
      1) ALYac30 (1).exe -> '알약 3.0 설치' 창 -> '동의(A)' 클릭 (프로세스는 rc=10으로 종료되며 '알매니저'로 핸드오프)
      2) '알매니저' 창 -> '설치를 시작합니다.' 클릭 -> 설치 완료 모달('알약 v3.0 설치가 완료되었습니다.') -> '확인' 클릭
      3) SecurityCenter2에 '알약' ON 등록될 때까지 Polling 대기
    """
    if is_alyac_installed():
        print(">>> [알약] 이미 설치됨 -> 스킵")
        return
    if not ALYAC_INSTALLER.exists():
        raise FileNotFoundError(f"알약 설치 파일이 없습니다: {ALYAC_INSTALLER}")

    print(f">>> [알약] 설치 시작: {ALYAC_INSTALLER}")
    proc = subprocess.Popen([str(ALYAC_INSTALLER)])

    # 1단계: '알약 3.0 설치' 약관 동의 ('동의(A)')
    _drive_wizard_until_exit(
        proc=proc,
        window_keywords=("알약", "ALYac"),
        advance_buttons=("동의", "다음", "빠른 설치", "설치", "확인"),
        finish_buttons=("마침", "완료"),
        timeout=min(90.0, timeout),
    )

    # 2단계: '알매니저' 창에서 '설치를 시작합니다.' -> 설치 완료 후 '확인' 클릭
    deadline = time.time() + timeout
    started_install = False
    completed_install = False
    while time.time() < deadline:
        if find_av_state(ALYAC_NAME) == "ON":
            completed_install = True
            break

        for win in Desktop(backend="uia").windows():
            try:
                title = (win.window_text() or "").strip()
                if "알매니저" not in title and "ALToolsManager" not in title:
                    continue

                # 모달 텍스트 확인 ('설치가 완료되었습니다')
                texts = [
                    (t.element_info.name or "").strip()
                    for t in win.descendants(control_type="Text")
                    if t.element_info.name
                ]
                is_done_modal = any("설치가 완료되었습니다" in t for t in texts)

                for btn in win.descendants(control_type="Button"):
                    if _is_system_titlebar_button(btn):
                        continue
                    bname = (btn.element_info.name or "").strip()
                    if not bname or not btn.is_enabled():
                        continue
                    if is_done_modal and bname in ("제품 실행", "확인"):
                        # '제품 실행'을 우선 클릭해 알약 트레이 아이콘(AYAgent)이 정상 상주하도록 함
                        if bname == "제품 실행":
                            print(f">>> [알매니저] 설치 완료 모달 '{bname}' 클릭")
                            _click_uia_control(btn)
                            completed_install = True
                            time.sleep(1.5)
                            break
                    if bname == "동의":
                        print(">>> [알매니저] 사용권 계약서 '동의' 버튼 클릭")
                        _click_uia_control(btn)
                        time.sleep(1.2)
                        break
                    if not started_install and "설치를 시작합니다" in bname:
                        print(f">>> [알매니저] '{bname}' 버튼 클릭")
                        _click_uia_control(btn)
                        started_install = True
                        time.sleep(1.5)
                        break
            except Exception:
                continue

        if completed_install:
            break
        time.sleep(1.0)

    # 알매니저 창 정리
    for win in Desktop(backend="uia").windows():
        try:
            if "알매니저" in (win.window_text() or ""):
                win.close()
        except Exception:
            pass

    wait_for_av_state(ALYAC_NAME, "ON", timeout=60.0)
    # '제품 실행'으로 열린 알약 메인 창('ALYac')을 닫아 화면을 가리지 않도록 정리 (트레이 에이전트는 유지)
    close_alyac_main_window()
    print(">>> [알약] 설치 및 SecurityCenter2 ON 등록 확인 완료")


def _get_process_image_path(pid: int) -> str:
    """PID에 해당하는 실행 파일의 전체 경로를 반환합니다 (조회 실패 시 빈 문자열)."""
    import ctypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    hproc = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not hproc:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = ctypes.c_ulong(len(buf))
        if ctypes.windll.kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        ctypes.windll.kernel32.CloseHandle(hproc)


def _is_alyac_uninstaller_window(win, title: str) -> bool:
    """
    알약 제거 마법사 / 보안 문자(CAPTCHA) / 재시작 확인 모달 창 여부를 판별합니다.
    - 알약 3.0 unins000.exe의 보안 문자 창은 frameless `#32770` 다이얼로그로 window_text()가 ''(빈 문자열)이며,
      자체 보호로 OpenProcess가 차단되거나 임시 경로에서 실행될 수 있으므로
      제목 + 프로세스명(unins*) + '#32770' 내부 텍스트('알약 제거하기'/'알약제거') 3중으로 식별합니다.
    """
    if title in ("ALYac", "알약"):
        return False
    if ("알약" in title or "ALYac" in title) and ("제거" in title or "삭제" in title):
        return True
    try:
        img = _get_process_image_path(win.process_id()).lower()
        if img:
            fname = Path(img).name
            if "unins" in fname and ("alyac" in img or "estsoft" in img or "temp" in img):
                return True
    except Exception:
        pass
    if not title:
        try:
            cls = (win.element_info.class_name or "").strip()
            if cls == "#32770":
                for t in win.descendants(control_type="Text"):
                    nm = (t.element_info.name or "").strip()
                    if "알약 제거하기" in nm or "알약제거" in nm:
                        return True
        except Exception:
            pass
    return False


def uninstall_alyac(timeout: float = 240.0) -> None:
    """
    알약(ALYac) 가시(GUI) 제거 (미설치 상태면 스킵, WinError 5 시 제어판 appwiz.cpl 폴백).
    - 제거 시작 전 화면을 가리는 알약 메인 창('ALYac')을 먼저 닫습니다.
    - unins000.exe를 사용자 데스크톱('WinSta0\\Default')에 실행하고 '알약 제거하기' 창을 최상단으로 활성화합니다.
    - 보안 문자(CAPTCHA) 입력 화면 감지 시 사용자 안내 로그를 출력하고 완료까지 대기하며,
      제거 후 '지금 재시작 하시겠습니까?' 모달은 반드시 '취소'를 눌러 재부팅을 방지합니다.
    """
    import win32con
    import win32gui
    from core.desktop_utils import bring_window_to_front, switch_to_user_desktop

    if not is_alyac_installed():
        print(">>> [알약] 미설치 상태 -> 제거 스킵")
        return
    entry = _find_uninstall_entry(("알약", "ALYac"))
    if not entry:
        raise AntivirusControlError("알약 제거 정보를 레지스트리에서 찾을 수 없습니다.")
    cmd = entry.get("UninstallString") or entry.get("QuietUninstallString")
    if not cmd:
        raise AntivirusControlError(f"알약 UninstallString 비어 있음: {entry}")

    switch_to_user_desktop()
    close_alyac_main_window()

    cmd_args = _parse_uninstall_cmd(cmd)
    print(f">>> [알약] 제거 시작: {cmd_args}")
    proc = None
    used_appwiz = False
    try:
        si = subprocess.STARTUPINFO()
        si.lpDesktop = "WinSta0\\Default"
        proc = subprocess.Popen(cmd_args, startupinfo=si)
    except (PermissionError, OSError):
        _launch_uninstall_via_appwiz("알약")
        used_appwiz = True
        proc = None

    captcha_notified = False
    retried_appwiz = used_appwiz
    brought_hwnds = set()
    start_ts = time.time()
    deadline = start_ts + timeout
    last_progress_log_ts = start_ts
    gone_since: Optional[float] = None
    completed = False

    while time.time() < deadline:
        found_uninstall_win = False
        acted = False
        alyac_still_installed = is_alyac_installed()
        for win in Desktop(backend="uia").windows():
            try:
                title = (win.window_text() or "").strip()
                if not _is_alyac_uninstaller_window(win, title):
                    continue
                if not win32gui.IsWindowVisible(win.handle):
                    continue

                found_uninstall_win = True
                gone_since = None

                # '알약 제거하기' 창이 다른 창 뒤에 가려지지 않도록 최상단 활성화
                if win.handle not in brought_hwnds or win32gui.IsIconic(win.handle):
                    bring_window_to_front(win.handle)
                    brought_hwnds.add(win.handle)
                    time.sleep(0.3)

                win_texts = [
                    (t.element_info.name or "").strip()
                    for t in win.descendants(control_type="Text")
                    if t.element_info.name
                ]
                edits = list(win.descendants(control_type="Edit"))
                is_alyac_remove_ui = (
                    "알약 제거하기" in title
                    or any("알약 제거하기" in t for t in win_texts)
                )

                # 1) '지금 재시작 하시겠습니까?' 모달 감지 시 반드시 '취소' 클릭 (재부팅 방지!)
                #    주의: 알약이 아직 설치된 상태에서는 owner-drawn CAPTCHA 창을 재시작 모달로 오인하면 안 됨
                is_reboot_modal = any("재시작" in t for t in win_texts)
                if not is_reboot_modal and is_alyac_remove_ui and len(edits) == 0 and not alyac_still_installed:
                    # 제거 완료 후 뜨는 owner-drawn 재시작 모달(Edit 없음 + 하단 버튼 2개) 판별
                    action_btns = []
                    for b in win.descendants(control_type="Button"):
                        r = b.rectangle()
                        if r.width() >= 45 and r.height() >= 25:
                            action_btns.append((r.left, b))
                    action_btns.sort(key=lambda x: x[0])
                    if len(action_btns) >= 2:
                        cancel_btn = action_btns[-1][1]
                        print(">>> [알약 제거] 재시작 확인 모달(owner-drawn) -> 우측 '취소' 클릭")
                        win32gui.PostMessage(cancel_btn.handle, win32con.BM_CLICK, 0, 0)
                        acted = True
                        time.sleep(0.6)
                        continue

                if is_reboot_modal:
                    clicked_cancel = False
                    for btn in win.descendants(control_type="Button"):
                        bname = (btn.element_info.name or "").strip()
                        if bname in ("취소", "아니요", "아니오", "아니요(N)"):
                            print(f">>> [알약 제거] 재시작 확인 팝업 -> '{bname}' 클릭")
                            _click_uia_control(btn)
                            acted = True
                            time.sleep(0.5)
                            clicked_cancel = True
                            break
                    if not clicked_cancel:
                        action_btns = []
                        for b in win.descendants(control_type="Button"):
                            r = b.rectangle()
                            if r.width() >= 45 and r.height() >= 25:
                                action_btns.append((r.left, b))
                        action_btns.sort(key=lambda x: x[0])
                        if len(action_btns) >= 2:
                            print(">>> [알약 제거] 재시작 확인 팝업 -> 우측 '취소' 클릭(BM_CLICK)")
                            win32gui.PostMessage(action_btns[-1][1].handle, win32con.BM_CLICK, 0, 0)
                            acted = True
                            time.sleep(0.6)
                    continue

                # 2) 보안 문자(CAPTCHA) 화면 감지 시 창을 전면으로 올리고 사용자 입력 대기
                if (
                    any("보안 문자" in t for t in win_texts)
                    or (is_alyac_remove_ui and (len(edits) > 0 or alyac_still_installed))
                ):
                    if not captcha_notified:
                        bring_window_to_front(win.handle)
                        print(
                            "\n>>> [사용자 입력 필요] '알약 제거하기' 창에 보안 문자를 입력하고 "
                            "[확인] 버튼을 눌러주세요! (입력 완료까지 대기 중...)\n"
                        )
                        captcha_notified = True
                        last_progress_log_ts = time.time()
                    continue

                if any("취소" in t for t in win_texts):
                    continue

                # 3) 일반 제거 마법사 진행/완료 버튼 클릭
                for btn in win.descendants(control_type="Button"):
                    if _is_system_titlebar_button(btn):
                        continue
                    bname = (btn.element_info.name or "").strip()
                    if not bname or not btn.is_enabled():
                        continue
                    if bname in ("취소", "아니요", "아니오", "닫기", "지금 다시 시작", "아니요(N)"):
                        continue
                    if any(k in bname for k in ("마침", "완료", "제거", "삭제", "다음", "예(Y)", "예", "확인")):
                        print(f">>> [알약 제거 마법사] '{title}' -> {bname!r} 클릭")
                        _click_uia_control(btn)
                        acted = True
                        time.sleep(0.8)
                        break
            except Exception:
                continue

        if not found_uninstall_win and not alyac_still_installed:
            if proc is not None and proc.poll() is not None:
                completed = True
                break
            if gone_since is None:
                gone_since = time.time()
            elif time.time() - gone_since >= 3.0:
                completed = True
                break
        else:
            gone_since = None

        if not found_uninstall_win and alyac_still_installed and not retried_appwiz and (time.time() - start_ts >= 10.0):
            print(">>> [알약 제거] 10초 내 제거 창 미감지 -> appwiz.cpl 폴백 제거 시도")
            retried_appwiz = True
            try:
                _launch_uninstall_via_appwiz("알약")
            except Exception as exc:
                print(f">>> [경고] appwiz.cpl 폴백 실패: {exc}")

        if acted:
            last_progress_log_ts = time.time()
        elif time.time() - last_progress_log_ts >= 30.0:
            elapsed = int(time.time() - start_ts)
            if captcha_notified:
                print(
                    f">>> [알약 제거] 사용자 보안 문자 입력 / 제거 완료 대기 중... (경과 {elapsed}초)"
                )
            elif found_uninstall_win:
                print(f">>> [알약 제거] 제거 마법사 진행 대기 중... (경과 {elapsed}초)")
            else:
                print(f">>> [알약 제거] 제거 창 대기 중... (경과 {elapsed}초)")
            last_progress_log_ts = time.time()

        time.sleep(0.8)

    if not completed:
        raise TimeoutError(
            f"알약 제거 마법사 완료 대기 시간 초과 ({timeout}초) — "
            "보안 문자(CAPTCHA) 입력 또는 제거가 완료되지 않았습니다."
        )

    wait_for_av_state(ALYAC_NAME, None, timeout=60.0)
    # 제거 완료 후 뜨는 '알약 제거하기 (지금 재시작 하시겠습니까?)' 모달은 owner-drawn(name='')이므로
    # 하단 우측 '취소' 버튼(약 72x39)을 BM_CLICK으로 눌러 재부팅 방지 및 창 정리
    reboot_deadline = time.time() + 10.0
    while time.time() < reboot_deadline:
        found_modal = False
        for win in Desktop(backend="uia").windows():
            try:
                title = (win.window_text() or "").strip()
                if _is_alyac_uninstaller_window(win, title):
                    found_modal = True
                    action_btns = []
                    for b in win.descendants(control_type="Button"):
                        r = b.rectangle()
                        if r.width() >= 45 and r.height() >= 25:
                            action_btns.append((r.left, b))
                    action_btns.sort(key=lambda x: x[0])
                    if len(action_btns) >= 2:
                        cancel_btn = action_btns[-1][1]
                        print(">>> [알약 제거 완료] '지금 재시작 하시겠습니까?' -> 우측 '취소' 클릭")
                        win32gui.PostMessage(cancel_btn.handle, win32con.BM_CLICK, 0, 0)
                        time.sleep(0.6)
                        break
            except Exception:
                continue
        if not found_modal:
            break
        time.sleep(0.5)
    print(">>> [알약] 제거 완료")


def ensure_installed_suite(need_v3: bool, need_alyac: bool) -> None:
    """
    목표 Suite에 맞춰 필요한 백신만 설치/제거합니다 (멱등성 보장).
    - Suite 1 (Defender 단독): need_v3=False, need_alyac=False
    - Suite 2 (알약 단독):     need_v3=False, need_alyac=True
    - Suite 3 (V3 + 알약):     need_v3=True,  need_alyac=True
    - Suite 4 (V3 단독):       need_v3=True,  need_alyac=False
    """
    if not need_v3 and is_v3_installed():
        uninstall_v3()
    if not need_alyac and is_alyac_installed():
        uninstall_alyac()
    if need_alyac and not is_alyac_installed():
        install_alyac()
    if need_v3 and not is_v3_installed():
        install_v3()


def _toggle_third_party_realtime_uia(
    product_label: str,
    window_keywords: Tuple[str, ...],
    exe_candidates: Tuple[Path, ...],
    toggle_keywords: Tuple[str, ...],
    enabled: bool,
    timeout: float = 20.0,
) -> None:
    """타사 백신(V3 Lite / 알약) UIA 기반 실시간 감시 ON/OFF 전환 및 SecurityCenter2 반영 대기"""
    expected_str = "ON" if enabled else "OFF"
    if find_av_state(product_label) == expected_str:
        print(f">>> [{product_label}] 이미 실시간 감시 {expected_str} 상태 -> 스킵")
        return

    # 앱 창 탐색, 없으면 실행 파일로 기동
    target_win = None
    for win in Desktop(backend="uia").windows():
        try:
            title = (win.window_text() or "").strip()
            if any(kw.lower() in title.lower() for kw in window_keywords):
                target_win = win
                break
        except Exception:
            continue

    if target_win is None:
        for exe in exe_candidates:
            if exe.exists():
                subprocess.Popen([str(exe)])
                break
        deadline = time.time() + 10.0
        while time.time() < deadline:
            for win in Desktop(backend="uia").windows():
                try:
                    title = (win.window_text() or "").strip()
                    if any(kw.lower() in title.lower() for kw in window_keywords):
                        target_win = win
                        break
                except Exception:
                    continue
            if target_win is not None:
                break
            time.sleep(0.5)

    if target_win is None:
        raise AntivirusControlError(
            f"{product_label} 메인 창을 열지 못해 실시간 감시를 {expected_str}로 전환할 수 없습니다."
        )

    toggled = False
    for ctrl in target_win.descendants():
        try:
            ct = ctrl.element_info.control_type
            nm = (ctrl.element_info.name or "").strip()
            if ct in ("Button", "CheckBox") and any(kw in nm for kw in toggle_keywords):
                _click_uia_control(ctrl)
                toggled = True
                break
        except Exception:
            continue

    if not toggled:
        raise AntivirusControlError(
            f"{product_label} 창에서 실시간 감시 토글 컨트롤({toggle_keywords})을 찾지 못했습니다."
        )

    # 일시 중지/확인 팝업이 뜨는 경우 자동 확인
    time.sleep(0.6)
    for win in Desktop(backend="uia").windows():
        try:
            title = (win.window_text() or "").strip()
            if any(kw.lower() in title.lower() for kw in window_keywords):
                for btn in win.descendants(control_type="Button"):
                    bname = (btn.element_info.name or "").strip()
                    if bname in ("예", "확인", "적용", "끄기", "일시 중지"):
                        _click_uia_control(btn)
                        break
        except Exception:
            continue

    wait_for_av_state(product_label, expected_str, timeout=timeout)


def set_v3_realtime(enabled: bool, timeout: float = 25.0) -> None:
    """
    AhnLab V3 Lite 실시간 검사 ON/OFF 제어.
    - 'AhnLab V3 Lite' 메인 창 -> '보안 상태 설정' -> '실시간 검사 사용 안 함'(OFF->ON) / '실시간 검사 사용'(ON->OFF)
    """
    from core.desktop_utils import bring_window_to_front

    expected_str = "ON" if enabled else "OFF"
    if find_av_state(V3_NAME) == expected_str:
        print(f">>> [{V3_NAME}] 이미 실시간 검사 {expected_str} 상태 -> 스킵")
        return

    dismiss_v3_popups_and_browser()

    import win32gui

    def _find_v3_main():
        for w in Desktop(backend="uia").windows():
            try:
                t = (w.window_text() or "").strip()
                if t == "AhnLab V3 Lite":
                    if win32gui.IsIconic(w.handle):
                        bring_window_to_front(w.handle)
                        time.sleep(0.3)
                    r = w.rectangle()
                    if r.width() >= 700 and r.height() >= 550:
                        return w
            except Exception:
                continue
        return None

    def _open_v3_via_windows_security(attempt: int) -> Any:
        close_windows_security_windows()
        os.startfile("windowsdefender://threat")
        sec_win = find_windows_security_window(timeout=10.0)
        if sec_win is None:
            print(f">>> [{V3_NAME}] Windows 보안 창 열기 실패 (시도 {attempt})")
            return None

        clicked_label = None
        try:
            bring_window_to_front(sec_win.handle)
            nav_clicked = False
            link_deadline = time.time() + 10.0
            while time.time() < link_deadline:
                # 1) '앱 열기' / 'AhnLab V3 Lite 열기' (enabled=True일 때는 '켜기'도 허용) 탐색
                target_ctrl = None
                fallback_ctrl = None
                fallback_label = None
                for ctrl in sec_win.descendants():
                    try:
                        ct = ctrl.element_info.control_type
                        if ct not in ("Hyperlink", "Button"):
                            continue
                        nm = (ctrl.element_info.name or "").strip()
                        if not ctrl.is_enabled():
                            continue
                        if nm in ("앱 열기", "AhnLab V3 Lite 열기"):
                            target_ctrl = ctrl
                            clicked_label = nm
                            break
                        if enabled and nm == "켜기" and fallback_ctrl is None:
                            fallback_ctrl = ctrl
                            fallback_label = nm
                    except Exception:
                        continue

                if target_ctrl is None and fallback_ctrl is not None:
                    target_ctrl = fallback_ctrl
                    clicked_label = fallback_label

                if target_ctrl is not None:
                    print(f">>> [{V3_NAME}] Windows 보안 '{clicked_label}' 클릭 (시도 {attempt})")
                    _click_uia_control(target_ctrl)
                    time.sleep(1.0)
                    break

                # 2) 간혹 홈 화면으로 열린 경우 좌측 '바이러스 및 위협 방지' 항목 클릭
                if not nav_clicked:
                    for item in sec_win.descendants(control_type="ListItem"):
                        try:
                            if (item.element_info.name or "").strip() == "바이러스 및 위협 방지":
                                _click_uia_control(item)
                                nav_clicked = True
                                time.sleep(0.6)
                                break
                        except Exception:
                            continue

                time.sleep(0.3)

            if clicked_label is None:
                print(f">>> [{V3_NAME}] Windows 보안에서 '앱 열기' 컨트롤을 찾지 못했습니다 (시도 {attempt})")
        finally:
            close_windows_security_windows()

        if clicked_label is None:
            return None

        wait_deadline = time.time() + 15.0
        while time.time() < wait_deadline:
            if find_av_state(V3_NAME) == expected_str:
                return "ALREADY_DONE"
            found_win = _find_v3_main()
            if found_win is not None:
                return found_win
            time.sleep(0.4)
        return None

    win = _find_v3_main()
    if win is None:
        # V3 자체 보호로 v3lite4.exe 직접 실행 시 WinError 5가 발생하므로 Windows 보안 '앱 열기'로 기동
        print(">>> [AhnLab V3 Lite] 메인 창 미표시 -> Windows 보안 '앱 열기'로 V3 창 열기 시도")
        for attempt in range(1, 3):
            res = _open_v3_via_windows_security(attempt)
            if res == "ALREADY_DONE":
                print(f">>> [{V3_NAME}] 실시간 검사 {expected_str} 반영 확인 완료")
                dismiss_v3_popups_and_browser()
                return
            if res is not None:
                win = res
                break
            time.sleep(1.0)

    if win is None:
        raise AntivirusControlError(
            f"{V3_NAME} 메인 창을 찾지 못해 실시간 검사를 {expected_str}로 전환할 수 없습니다."
        )

    bring_window_to_front(win.handle)
    time.sleep(0.5)

    try:
        # '보안 상태 설정' 패널이 아직 안 열려 있으면 클릭하고 버튼이 나타날 때까지 대기
        target_btn_name = "실시간 검사 사용 안 함" if enabled else "실시간 검사 사용"
        has_rt_btn = any(
            (b.element_info.name or "").strip() in ("실시간 검사 사용", "실시간 검사 사용 안 함")
            for b in win.descendants(control_type="Button")
        )
        if not has_rt_btn:
            for b in win.descendants(control_type="Button"):
                if (b.element_info.name or "").strip() == "보안 상태 설정":
                    _click_uia_control(b)
                    break
            panel_deadline = time.time() + 6.0
            while time.time() < panel_deadline:
                if any(
                    (b.element_info.name or "").strip() in ("실시간 검사 사용", "실시간 검사 사용 안 함")
                    for b in win.descendants(control_type="Button")
                ):
                    break
                time.sleep(0.25)

        for b in win.descendants(control_type="Button"):
            if (b.element_info.name or "").strip() == target_btn_name:
                print(f">>> [{V3_NAME}] '{target_btn_name}' 클릭 -> {expected_str}")
                try:
                    b.click_input()
                except Exception:
                    _click_uia_control(b)
                break

        # V3 실시간 검사 OFF 시 뜨는 확인 팝업('그래도 끝내시겠습니까?' -> '예(Y)') 자동 클릭
        import ctypes
        from pywinauto import Application

        deadline = time.time() + timeout
        while time.time() < deadline:
            if find_av_state(V3_NAME) == expected_str:
                print(f">>> [{V3_NAME}] 실시간 검사 {expected_str} 반영 확인 완료")
                return
            if not enabled:
                candidates = []
                try:
                    ph = ctypes.windll.user32.GetLastActivePopup(win.handle)
                    if ph and ph != win.handle:
                        candidates.append(Application(backend="uia").connect(handle=ph).window(handle=ph))
                except Exception:
                    pass
                for w in Desktop(backend="uia").windows():
                    try:
                        t = (w.window_text() or "").strip()
                        if t == "AhnLab V3 Lite":
                            r = w.rectangle()
                            if not (r.width() >= 700 and r.height() >= 550):
                                candidates.append(w)
                    except Exception:
                        continue
                for w in candidates:
                    try:
                        for btn in w.descendants(control_type="Button"):
                            bn = (btn.element_info.name or "").strip()
                            if bn in ("예(Y)", "예", "확인") and btn.is_enabled():
                                print(f">>> [{V3_NAME}] 실시간 검사 종료 확인 팝업 -> '{bn}' 클릭")
                                _click_uia_control(btn)
                                time.sleep(0.8)
                                break
                    except Exception:
                        continue
            time.sleep(0.35)

        wait_for_av_state(V3_NAME, expected_str, timeout=5.0)
    finally:
        # 테스트 조작이 끝난 V3 창과 부가 팝업을 반드시 닫아 다음 테스트 화면을 가리지 않도록 정리
        try:
            win.close()
        except Exception:
            pass
        dismiss_v3_popups_and_browser()


def set_alyac_realtime(enabled: bool, timeout: float = 25.0) -> None:
    """
    알약(ALYac 3.0) 실시간 감시 ON/OFF 제어.
    - AYMain.exe 홈 화면 우측 상단 '실시간 감시' 토글 버튼(약 31x18 pill)에
      비동기 PostMessage(BM_CLICK)을 전송하고, 확인 팝업이 뜨면 자동 승인한 뒤
      SecurityCenter2 반영까지 Polling 대기합니다.
    """
    import ctypes
    import threading
    import win32con
    import win32gui
    from pywinauto import Application
    from core.desktop_utils import bring_window_to_front

    expected_str = "ON" if enabled else "OFF"
    if find_av_state(ALYAC_NAME) == expected_str:
        print(f">>> [{ALYAC_NAME}] 이미 실시간 감시 {expected_str} 상태 -> 스킵")
        close_alyac_main_window()
        return

    alyac_exes = (
        Path(r"C:\Program Files\ESTsoft\ALYac\AYMain.exe"),
        Path(r"C:\Program Files (x86)\ESTsoft\ALYac\AYMain.exe"),
        Path(r"C:\Program Files\ESTsoft\ALYac\AYUI.exe"),
    )

    def _find_alyac_win():
        for w in Desktop(backend="uia").windows():
            try:
                t = (w.window_text() or "").strip()
                if t == "ALYac" or "알약" in t:
                    return w
            except Exception:
                continue
        return None

    win = _find_alyac_win()
    opened_by_us = False
    if win is None:
        for exe in alyac_exes:
            if exe.exists():
                # DETACHED_PROCESS로 실행하여 종료 시 트레이 아이콘(AYAgent)에 영향이 없도록 함
                os.startfile(str(exe))
                opened_by_us = True
                break
        deadline = time.time() + 12.0
        while time.time() < deadline:
            win = _find_alyac_win()
            if win is not None:
                break
            time.sleep(0.4)

    if win is None:
        raise AntivirusControlError(
            f"{ALYAC_NAME} 메인 창(AYMain.exe)을 열지 못해 실시간 감시를 {expected_str}로 전환할 수 없습니다."
        )

    try:
        bring_window_to_front(win.handle)
        time.sleep(1.0)

        # 홈 화면 우측의 2개 pill 토글(실시간 감시, 랜섬웨어 차단) 중 상단 버튼 탐색
        toggles = []
        for b in win.descendants(control_type="Button"):
            try:
                r = b.rectangle()
                if 24 <= r.width() <= 45 and 12 <= r.height() <= 26:
                    toggles.append((r.top, b))
            except Exception:
                continue
        toggles.sort(key=lambda x: x[0])

        if not toggles:
            raise AntivirusControlError(
                f"{ALYAC_NAME} 메인 창에서 실시간 감시 토글 버튼을 찾지 못했습니다."
            )

        from PIL import ImageGrab

        rt_btn = toggles[0][1]

        def _is_pill_on() -> bool:
            r = rt_btn.rectangle()
            px = ImageGrab.grab((r.left + 4, r.top + 4, r.left + 10, r.top + 10)).getpixel((2, 2))
            # ON=초록(10, 200, 97), OFF=회색(190, 199, 209)
            return px[1] > 140 and px[0] < 100

        def _handle_stop_confirm_modal(click_confirm: bool) -> bool:
            """알약 '실시간 감시 중지 확인' 모달이 떠 있으면 확인(좌측) 또는 취소(우측) 클릭"""
            popup_hwnd = ctypes.windll.user32.GetLastActivePopup(win.handle)
            if not popup_hwnd or popup_hwnd == win.handle:
                return False
            try:
                pw = Application(backend="uia").connect(handle=popup_hwnd).window(handle=popup_hwnd)
                action_btns = []
                for d in pw.descendants(control_type="Button"):
                    r = d.rectangle()
                    if r.width() >= 45 and r.height() >= 25:
                        action_btns.append((r.left, d))
                action_btns.sort(key=lambda x: x[0])
                if action_btns:
                    target_b = action_btns[0][1] if click_confirm else action_btns[-1][1]
                    label = "확인" if click_confirm else "취소"
                    print(f">>> [{ALYAC_NAME}] 실시간 감시 중지 확인 모달 감지 -> '{label}' 버튼 클릭")
                    win32gui.PostMessage(target_b.handle, win32con.BM_CLICK, 0, 0)
                    time.sleep(0.6)
                    return True
            except Exception:
                pass
            return False

        # 이전에 열려 있던 잔여 확인 모달이 있으면 먼저 취소로 닫고 시작
        _handle_stop_confirm_modal(click_confirm=False)

        for attempt in range(2):
            if find_av_state(ALYAC_NAME) == expected_str:
                return
            bring_window_to_front(win.handle)
            time.sleep(0.3)
            pill_on = _is_pill_on()
            if pill_on == enabled:
                # UI는 이미 목표 상태인데 SecurityCenter2만 아직 동기화 안 된 경우:
                # 절대 토글을 반대로 누르지 않고, 먼저 동기화 대기 후 여전히 불일치면 OFF->ON 리셋
                try:
                    wait_for_av_state(ALYAC_NAME, expected_str, timeout=8.0)
                    return
                except TimeoutError:
                    if enabled:
                        print(f">>> [{ALYAC_NAME}] UI=ON이나 WSC=OFF 불일치 -> OFF 후 재활성화(리셋) 시도")
                        t_off = threading.Thread(
                            target=lambda: win32gui.SendMessage(rt_btn.handle, win32con.BM_CLICK, 0, 0),
                            daemon=True,
                        )
                        t_off.start()
                        reset_end = time.time() + 6.0
                        while time.time() < reset_end:
                            if _handle_stop_confirm_modal(click_confirm=True):
                                break
                            time.sleep(0.25)
                        time.sleep(1.5)
                        pill_on = _is_pill_on()

            if pill_on == enabled:
                continue

            print(f">>> [{ALYAC_NAME}] 실시간 감시 토글 -> {expected_str} (BM_CLICK, pill_on={pill_on}, 시도 {attempt + 1})")
            click_thread = threading.Thread(
                target=lambda: win32gui.SendMessage(rt_btn.handle, win32con.BM_CLICK, 0, 0),
                daemon=True,
            )
            click_thread.start()

            sub_deadline = time.time() + (timeout / 2.0 if attempt == 0 else timeout)
            while time.time() < sub_deadline:
                if find_av_state(ALYAC_NAME) == expected_str:
                    print(f">>> [{ALYAC_NAME}] 실시간 감시 {expected_str} 반영 확인 완료")
                    return
                if not enabled:
                    _handle_stop_confirm_modal(click_confirm=True)
                time.sleep(0.35)

        wait_for_av_state(ALYAC_NAME, expected_str, timeout=5.0)
    finally:
        # 트레이 아이콘은 유지하면서 조작이 끝난 알약 메인 창은 항상 닫아 화면 정리
        close_alyac_main_window()


def update_alyac_db(timeout: float = 600.0) -> None:
    """
    알약(ALYac 3.0) 최신 DB/엔진 업데이트를 실행하고 SecurityCenter2에
    'UP_TO_DATE'(최신 상태)로 반영될 때까지 대기합니다.
    1) 이미 최신 상태이면 스킵
    2) AYUpdate.exe 실행 및 AYMain.exe 홈 화면 확인
       - 이미 '업데이트 진행 중'(aid='-31981')이면 완료까지 대기
       - 대기 상태이면 파란색 '업데이트 확인' 카드 버튼(aid='-31928', 약 185x120 우측 카드) 클릭
    3) 초기 전체 DB 업데이트는 환경(특히 V3 공존 시)에 따라 4~8분 소요될 수 있으므로
       기본 timeout=600초(10분)로 폴링 대기하며, 완료 즉시 반환합니다.
    """
    import win32con
    import win32gui
    from core.desktop_utils import bring_window_to_front

    if not is_alyac_installed():
        raise AntivirusControlError("알약이 설치되어 있지 않아 업데이트를 실행할 수 없습니다.")

    if find_av_update_state(ALYAC_NAME) == "UP_TO_DATE":
        print(f">>> [{ALYAC_NAME}] 이미 최신 상태(UP_TO_DATE) -> 업데이트 스킵")
        close_alyac_main_window()
        return

    alyac_dirs = (
        Path(r"C:\Program Files\ESTsoft\ALYac"),
        Path(r"C:\Program Files (x86)\ESTsoft\ALYac"),
    )

    def _find_alyac_win():
        for w in Desktop(backend="uia").windows():
            try:
                t = (w.window_text() or "").strip()
                if t in ("ALYac", "알약") or ("알약" in t and "업데이트" in t):
                    return w
            except Exception:
                continue
        return None

    # 1차: 전용 업데이터(AYUpdate.exe)가 있으면 우선 실행
    updater_started = False
    for d in alyac_dirs:
        updater = d / "AYUpdate.exe"
        if updater.exists():
            print(f">>> [{ALYAC_NAME}] 전용 업데이터 실행: {updater}")
            try:
                os.startfile(str(updater))
                updater_started = True
                break
            except Exception as exc:
                print(f">>> [{ALYAC_NAME}] AYUpdate.exe 실행 실패 -> AYMain.exe 폴백 ({exc})")

    # 2차: AYMain.exe 메인 창 열기 (진행 상태 확인 및 미시작 시 '업데이트 확인' 카드 클릭용)
    win = _find_alyac_win()
    if win is None:
        for d in alyac_dirs:
            for exe_name in ("AYMain.exe", "AYUI.exe"):
                exe = d / exe_name
                if exe.exists():
                    print(f">>> [{ALYAC_NAME}] 메인 창 실행: {exe}")
                    os.startfile(str(exe))
                    break
            else:
                continue
            break

        open_deadline = time.time() + 15.0
        while time.time() < open_deadline:
            if find_av_update_state(ALYAC_NAME) == "UP_TO_DATE":
                print(f">>> [{ALYAC_NAME}] 업데이트 완료(UP_TO_DATE) 확인")
                close_alyac_main_window()
                return
            win = _find_alyac_win()
            if win is not None:
                break
            time.sleep(0.5)

    try:
        clicked_update = False
        start_ts = time.time()
        deadline = start_ts + timeout
        last_log_ts = start_ts

        while time.time() < deadline:
            if find_av_update_state(ALYAC_NAME) == "UP_TO_DATE":
                elapsed = int(time.time() - start_ts)
                print(f">>> [{ALYAC_NAME}] SecurityCenter2 최신 상태(UP_TO_DATE) 반영 완료 ({elapsed}초 소요)")
                return

            win = _find_alyac_win()
            status_text = ""
            if win is not None:
                try:
                    # 하단 상태 텍스트 확인 (aid='-31981': '업데이트 진행 중' 또는 '마지막 DB 업데이트 ...')
                    card_buttons = []
                    update_btn_by_aid = None
                    for ctrl in win.descendants():
                        ct = ctrl.element_info.control_type
                        nm = (ctrl.element_info.name or "").strip()
                        aid = (ctrl.element_info.automation_id or "").strip()
                        if ct == "Text" and (aid == "-31981" or "업데이트" in nm):
                            status_text = nm
                        elif ct == "Button":
                            if aid == "-31928":
                                update_btn_by_aid = ctrl
                            else:
                                r = ctrl.rectangle()
                                if 150 <= r.width() <= 220 and 90 <= r.height() <= 150:
                                    card_buttons.append((r.left, ctrl))
                            if clicked_update and nm in ("확인", "완료") and ctrl.is_enabled():
                                print(f">>> [{ALYAC_NAME}] 업데이트 완료 버튼 '{nm}' 클릭")
                                _click_uia_control(ctrl)
                                time.sleep(1.0)

                    is_updating = "진행 중" in status_text
                    if is_updating:
                        clicked_update = True

                    # 아직 업데이트가 시작되지 않았고 3초 이상 지났으면 '업데이트 확인' 파란 카드 클릭
                    if not clicked_update and (not updater_started or time.time() - start_ts >= 5.0):
                        target_btn = update_btn_by_aid
                        if target_btn is None and len(card_buttons) >= 2:
                            card_buttons.sort(key=lambda x: x[0])
                            target_btn = card_buttons[1][1]
                        if target_btn is not None:
                            try:
                                bring_window_to_front(win.handle)
                            except Exception:
                                pass
                            print(f">>> [{ALYAC_NAME}] 홈 화면 '업데이트 확인' 카드 버튼 클릭 (BM_CLICK)")
                            win32gui.PostMessage(target_btn.handle, win32con.BM_CLICK, 0, 0)
                            clicked_update = True
                            time.sleep(2.0)
                except Exception:
                    pass

            if time.time() - last_log_ts >= 20.0:
                elapsed = int(time.time() - start_ts)
                print(
                    f">>> [{ALYAC_NAME}] 업데이트 완료 대기 중... "
                    f"(경과 {elapsed}초, 상태={status_text or '확인중'!r})"
                )
                last_log_ts = time.time()

            time.sleep(2.0)

        wait_for_av_update_state(ALYAC_NAME, "UP_TO_DATE", timeout=10.0)
    finally:
        close_alyac_main_window()


def ensure_alyac_outdated(timeout: float = 240.0) -> None:
    """
    알약(ALYac)이 '업데이트 필요(OUT_OF_DATE)' 상태가 되도록 보장합니다.
    - 미설치 상태: 신규 설치 (설치 직후 DB가 구버전이라 OUT_OF_DATE)
    - 이미 최신 상태(UP_TO_DATE): 제거 후 재설치하여 구버전 상태 재현
    """
    if not is_alyac_installed():
        install_alyac(timeout=timeout)
    elif find_av_update_state(ALYAC_NAME) == "UP_TO_DATE":
        print(
            f">>> [{ALYAC_NAME}] 현재 최신 상태(UP_TO_DATE) -> "
            "업데이트 필요(OUT_OF_DATE) 상태 재현을 위해 재설치 진행"
        )
        uninstall_alyac(timeout=timeout)
        install_alyac(timeout=timeout)
    else:
        print(f">>> [{ALYAC_NAME}] 이미 업데이트 필요(OUT_OF_DATE) 상태 -> 재설치 스킵")
        return

    try:
        wait_for_av_update_state(ALYAC_NAME, "OUT_OF_DATE", timeout=15.0, interval=1.0)
        print(f">>> [{ALYAC_NAME}] 업데이트 필요(OUT_OF_DATE) 상태 확인 완료")
    except TimeoutError:
        print(
            f">>> [경고] 알약 설치 직후 SecurityCenter2 업데이트 상태="
            f"{get_antivirus_update_map()} (PSI 실제 점검 결과로 최종 확인 진행)"
        )
