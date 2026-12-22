"""
보안점검 4번(한글 프로그램 최신 보안 패치 점검) 전용 OS / 한글 2024 / 한컴 업데이터 / 패치 마법사 제어기

지원 기능:
- 설치된 한컴오피스 한글 제품 레지스트리(Uninstall 64/32bit) 및 Hwp.exe 파일 버전 탐지
- 한글 2024 구버전 자동 설치 (Hwp130.msi 무인 설치 우선 + Install.exe UIA 폴백, 재부팅 억제)
- 설치된 한컴오피스 한글 전체 자동 제거 (msiexec /x 무인 제거 우선 + HOffice2024_Delete.exe 폴백)
- 조치 방식 1(한컴 업데이터 열기): 업데이터 실행 감지, 미진행 종료, 실제 업데이트 완료(재부팅 미진행)
- 조치 방식 2(에이전트 패치 설치): 패치 마법사 실행 감지, 진행 중 취소, 설치 완료(재부팅 아니오 선택)
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
import winreg

from pywinauto import Desktop
import win32con
import win32gui
import win32process

HWP2024_INSTALLER_DIR = Path(r"C:\Users\test2\Desktop\한글 2024\HWP2024_NH")
HWP2024_INSTALL_EXE = HWP2024_INSTALLER_DIR / "Install.exe"
HWP2024_MSI = HWP2024_INSTALLER_DIR / "Install" / "Hwp130.msi"
HWP2024_DELETE_EXE = HWP2024_INSTALLER_DIR / "Install" / "Install_UI" / "HOffice2024_Delete.exe"

# InstallerConfig.ini 기준 기본값
HWP2024_ECDATA = "O5ZGSS75T4ASEJ0ZCY8F"
HWP2024_PRODUCT_CODE = "{892CD7B6-CB77-46AE-9CF4-78807B120069}"

# 한글 본체가 아닌 한컴 부가 도구(어시스턴트, 한컴싸인, 웹 컴포넌트 등) 제외 키워드
_HWP_EXCLUDE_KEYWORDS = (
    "어시스턴트",
    "assistant",
    "한컴싸인",
    "hancomsign",
    "웹 컴포넌트",
    "webcomponent",
    "web component",
    "mcp",
    "pubdocfilter",
    "뷰어",
    "viewer",
    "한컴타자",
    "한컴사전",
    "한셀",
    "한쇼",
)

_HWP_INCLUDE_KEYWORDS = (
    "한컴오피스",
    "hancom office",
    "한글 20",
    "hwp 20",
)

_REBOOT_PROMPT_KEYWORDS = (
    "다시 시작",
    "재부팅",
    "재시작",
    "restart",
    "reboot",
)

_UPDATER_PROCESS_PREFIXES = (
    "hncupdate",
    "hncautoupdate",
    "hancomupdate",
    "hofficeupdate",
)

_UPDATER_TITLE_KEYWORDS = (
    "한컴 자동 업데이트",
    "한컴 업데이터",
    "한컴오피스 업데이트",
    "한컴오피스 2024 업데이트",
    "hancom update",
    "hancom updater",
    "hncupdate",
)

_PATCH_WIZARD_TITLE_KEYWORDS = (
    "한컴오피스",
    "한글 2024",
    "한글2024",
    "한글 패치",
    "한컴 패치",
    "hwp",
    "hoffice",
    "패치 마법사",
    "업데이트 마법사",
    "installshield",
)

_GUID_RE = re.compile(r"\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}")


class HwpControlError(RuntimeError):
    """한컴오피스 한글 설치/제거/패치 제어 실패"""


def _run_powershell(script: str, timeout: float = 30.0) -> Tuple[int, str, str]:
    res = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    return res.returncode, res.stdout.strip(), res.stderr.strip()


def _is_hwp_product_name(display_name: str) -> bool:
    low = (display_name or "").strip().lower()
    if not low:
        return False
    if any(ex in low for ex in _HWP_EXCLUDE_KEYWORDS):
        return False
    return any(inc in low for inc in _HWP_INCLUDE_KEYWORDS)


def get_installed_hwp_entries() -> List[Dict[str, str]]:
    """
    Windows Uninstall 레지스트리(64/32비트)에서 설치된 한컴오피스 한글 본체 항목 목록 반환.
    """
    entries: List[Dict[str, str]] = []
    seen_keys = set()
    uninstall_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"

    for root_name, root_hive in (("HKLM", winreg.HKEY_LOCAL_MACHINE), ("HKCU", winreg.HKEY_CURRENT_USER)):
        for view_flag in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                base_key = winreg.OpenKey(root_hive, uninstall_path, 0, winreg.KEY_READ | view_flag)
            except OSError:
                continue
            with base_key:
                sub_idx = 0
                while True:
                    try:
                        sub_name = winreg.EnumKey(base_key, sub_idx)
                    except OSError:
                        break
                    sub_idx += 1
                    try:
                        with winreg.OpenKey(base_key, sub_name, 0, winreg.KEY_READ | view_flag) as sk:
                            def _read_str(vname: str) -> str:
                                try:
                                    v, _ = winreg.QueryValueEx(sk, vname)
                                    return str(v).strip() if v is not None else ""
                                except OSError:
                                    return ""

                            display_name = _read_str("DisplayName")
                            if not _is_hwp_product_name(display_name):
                                continue
                            display_version = _read_str("DisplayVersion")
                            install_loc = _read_str("InstallLocation")
                            uninstall_str = _read_str("UninstallString")
                            quiet_uninstall = _read_str("QuietUninstallString")

                            # GUID 추출 (서브키명 또는 UninstallString)
                            m_guid = _GUID_RE.search(sub_name) or _GUID_RE.search(uninstall_str)
                            product_code = m_guid.group(0) if m_guid else ""
                            dedup_id = (product_code.upper() or display_name.lower(), display_version)
                            if dedup_id in seen_keys:
                                continue
                            seen_keys.add(dedup_id)

                            entries.append(
                                {
                                    "hive": root_name,
                                    "subkey": sub_name,
                                    "display_name": display_name,
                                    "display_version": display_version,
                                    "install_location": install_loc,
                                    "uninstall_string": uninstall_str,
                                    "quiet_uninstall_string": quiet_uninstall,
                                    "product_code": product_code,
                                }
                            )
                    except OSError:
                        continue
    return entries


def find_hwp_executables() -> List[Path]:
    """시스템 내 설치된 한컴오피스 한글 실행 파일(Hwp.exe) 경로 목록 탐색"""
    roots = [
        Path(r"C:\Program Files (x86)\Hnc"),
        Path(r"C:\Program Files\Hnc"),
    ]
    found: List[Path] = []
    seen = set()
    for root in roots:
        if not root.exists():
            continue
        for exe in root.rglob("Hwp.exe"):
            low = str(exe).lower()
            if "viewer" in low or "뷰어" in low:
                continue
            key = low
            if key not in seen:
                seen.add(key)
                found.append(exe)
    return found


def get_file_version(path: Path) -> str:
    """실행 파일의 PE FileVersion/ProductVersion 문자열 반환"""
    if not path.exists():
        return ""
    ps = (
        f"$vi = (Get-Item -LiteralPath '{str(path)}').VersionInfo; "
        "if ($vi.FileVersion) { $vi.FileVersion } else { $vi.ProductVersion }"
    )
    rc, out, _ = _run_powershell(ps, timeout=15.0)
    if rc == 0 and out:
        return out.strip().replace(",", ".").replace(" ", "")
    return ""


def parse_version_tuple(version_str: str) -> Tuple[int, ...]:
    """버전 문자열(예: '13.0.0.1408')을 비교 가능한 정수 튜플로 변환"""
    nums = re.findall(r"\d+", version_str or "")
    return tuple(int(n) for n in nums)


def get_hwp2024_version() -> str:
    """
    현재 설치된 한글 2024의 대표 버전 문자열 반환 (미설치 시 빈 문자열).
    Hwp.exe 파일 버전을 우선 사용하고, 없으면 Uninstall DisplayVersion을 사용합니다.
    """
    for exe in find_hwp_executables():
        low = str(exe).lower()
        if "2024" in low or "hoffice130" in low or "hwp130" in low:
            ver = get_file_version(exe)
            if ver:
                return ver
    # 일반 Hwp.exe 폴백
    exes = find_hwp_executables()
    if exes:
        ver = get_file_version(exes[0])
        if ver:
            return ver
    for entry in get_installed_hwp_entries():
        if "2024" in entry["display_name"] and entry["display_version"]:
            return entry["display_version"]
    entries = get_installed_hwp_entries()
    if entries:
        return entries[0].get("display_version", "")
    return ""


def is_hwp_installed() -> bool:
    """한컴오피스 한글 본체가 설치되어 있는지 여부 반환"""
    return bool(get_installed_hwp_entries() or find_hwp_executables())


def _kill_processes_by_names(names: Sequence[str]) -> None:
    for name in names:
        try:
            subprocess.run(
                ["taskkill", "/F", "/IM", name],
                capture_output=True,
                timeout=10,
            )
        except Exception:
            pass


def _list_running_processes() -> List[Tuple[int, str]]:
    """현재 실행 중인 (pid, process_name_lower) 목록 조회"""
    ps = "Get-Process | ForEach-Object { \"$($_.Id)|$($_.ProcessName)\" }"
    rc, out, _ = _run_powershell(ps, timeout=15.0)
    result: List[Tuple[int, str]] = []
    if rc != 0:
        return result
    for line in out.splitlines():
        if "|" not in line:
            continue
        pid_s, pname = line.split("|", 1)
        if pid_s.strip().isdigit():
            result.append((int(pid_s.strip()), pname.strip().lower()))
    return result


def _get_process_name_by_pid(pid: int) -> str:
    for p_id, pname in _list_running_processes():
        if p_id == pid:
            return pname
    return ""


def _enum_visible_top_windows() -> List[Dict[str, Any]]:
    """현재 데스크톱의 가시 최상위 창 목록({hwnd, pid, title, class_name}) 반환"""
    windows: List[Dict[str, Any]] = []

    def _cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = (win32gui.GetWindowText(hwnd) or "").strip()
        cls = (win32gui.GetClassName(hwnd) or "").strip()
        if not title and cls not in ("#32770", "MsiDialogCloseClass"):
            return
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
        except Exception:
            pid = 0
        windows.append({"hwnd": hwnd, "pid": pid, "title": title, "class_name": cls})

    win32gui.EnumWindows(_cb, None)
    return windows


def _extract_window_texts_and_buttons(hwnd: int) -> Tuple[str, List[Tuple[str, Any]]]:
    """지정 HWND 창의 UIA 전체 텍스트 요약 및 (버튼명, UIA요소) 목록 반환"""
    try:
        win = Desktop(backend="uia").window(handle=hwnd)
        texts: List[str] = []
        buttons: List[Tuple[str, Any]] = []
        for desc in win.descendants():
            ct = desc.element_info.control_type
            nm = (desc.element_info.name or "").strip()
            if not nm:
                continue
            if ct in ("Text", "Static", "Window", "Pane"):
                if nm not in texts:
                    texts.append(nm)
            elif ct in ("Button", "CheckBox", "RadioButton"):
                buttons.append((nm, desc))
        return "\n".join(texts), buttons
    except Exception:
        return "", []


def _click_uia_button(btn: Any) -> bool:
    try:
        if not btn.is_enabled():
            return False
    except Exception:
        pass
    try:
        btn.invoke()
        return True
    except Exception:
        pass
    try:
        btn.click_input()
        return True
    except Exception:
        return False


def _match_button(buttons: List[Tuple[str, Any]], candidates: Sequence[str]) -> Optional[Tuple[str, Any]]:
    """버튼 목록에서 후보 키워드와 정확 일치 -> 부분 일치 순으로 탐색"""
    # 1) 정확 일치 (단축키 표기 '예(&Y)', '종료(F)', '다음(N) >' 등의 괄호/화살표/앰퍼샌드 정규화)
    def _norm(s: str) -> str:
        s = re.sub(r"\(&?[A-Za-z0-9]\)", "", s)
        return s.replace("&", "").replace(">", "").replace("<", "").replace(" ", "").strip().lower()

    for cand in candidates:
        c_norm = _norm(cand)
        for nm, el in buttons:
            if _norm(nm) == c_norm:
                return nm, el
    for cand in candidates:
        c_norm = _norm(cand)
        for nm, el in buttons:
            if c_norm in _norm(nm):
                return nm, el
    return None


def _is_reboot_dialog(title: str, body_text: str) -> bool:
    combined = f"{title}\n{body_text}".lower()
    return any(kw in combined for kw in _REBOOT_PROMPT_KEYWORDS)


_EXCLUDED_WINDOW_PROCS = (
    "antigravity",
    "code",
    "takeeper",
    "chrome",
    "msedge",
    "firefox",
    "explorer",
    "powershell",
    "pwsh",
    "cmd",
    "windowsterminal",
    "python",
)
_EXCLUDED_WINDOW_TITLE_KEYWORDS = (
    "antigravity",
    "visual studio code",
    "내pc보안점검",
    "takeeper",
    "chrome",
    "edge",
    "파일 탐색기",
    "powershell",
)


def _is_excluded_window(title: str, process_name: str) -> bool:
    """IDE/브라우저/탐색기/터미널/보안점검 앱 등 설치·제거 마법사가 아닌 창을 제외합니다."""
    pname_l = (process_name or "").lower()
    if any(ex in pname_l for ex in _EXCLUDED_WINDOW_PROCS):
        return True
    tl = (title or "").lower()
    if any(kw in tl for kw in _EXCLUDED_WINDOW_TITLE_KEYWORDS):
        return True
    return False


def _drive_wix_install_wizard(proc: subprocess.Popen, timeout: float = 420.0) -> None:
    """Install.exe / Install_UI.exe WixSharp GUI 마법사를 UIA로 자동 진행 (재부팅 억제)"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        # Install.exe가 Install_UI.exe를 띄우고 먼저 종료할 수 있으므로 설치 UI 프로세스명만 감시
        # (Windows 기본 msiserver 서비스 msiexec.exe는 설치 완료 후에도 수분간 상주하므로 제외)
        proc_map = dict(_list_running_processes())
        procs = list(proc_map.values())
        installer_alive = (proc.poll() is None) or any(
            p in ("install_ui", "install", "setup") for p in procs
        )
        if not installer_alive and is_hwp_installed():
            return

        for w in _enum_visible_top_windows():
            pname = proc_map.get(w["pid"], "")
            if _is_excluded_window(w["title"], pname):
                continue
            title_l = w["title"].lower()
            is_installer_proc = (
                w["pid"] == proc.pid
                or pname in ("install_ui", "install", "setup", "msiexec")
                or pname.startswith(("hoffice", "hwp", "hnc"))
            )
            if not is_installer_proc:
                continue
            if not any(k in title_l for k in ("한컴", "한글", "hancom", "hwp", "설치", "install")):
                continue

            body, all_buttons = _extract_window_texts_and_buttons(w["hwnd"])
            buttons = _filter_out_titlebar_buttons(all_buttons, allow_close=False)
            if not buttons:
                continue

            # 재부팅 안내 창이면 무조건 '아니오' / '나중에'
            if _is_reboot_dialog(w["title"], body):
                hit = _match_button(buttons, ("아니오", "나중에", "취소", "No"))
                if hit:
                    print(f">>> [HWP 설치] 재부팅 안내 감지 -> '{hit[0]}' 클릭 (재부팅 안 함)")
                    _click_uia_button(hit[1])
                    time.sleep(1.0)
                    continue

            # 약관 동의 체크박스가 있으면 먼저 체크
            for nm, el in buttons:
                if el.element_info.control_type == "CheckBox" and any(k in nm for k in ("동의", "수락", "agree")):
                    try:
                        if el.get_toggle_state() == 0:
                            el.toggle()
                            print(f">>> [HWP 설치] 약관 동의 체크: {nm!r}")
                            time.sleep(0.3)
                    except Exception:
                        pass

            real_btns = [(nm, el) for nm, el in buttons if el.element_info.control_type == "Button"]
            hit = _match_button(
                real_btns,
                ("동의함", "동의", "설치", "다음", "마침", "완료", "확인", "예"),
            )
            if hit:
                print(f">>> [HWP 설치] 창({w['title']!r}) 버튼 클릭: {hit[0]!r}")
                _click_uia_button(hit[1])
                time.sleep(1.0)

        time.sleep(1.0)

    raise TimeoutError(f"한글 2024 GUI 설치 마법사 완료 대기 시간 초과({timeout}s)")


def install_hwp2024(timeout: float = 420.0, use_msi_silent: Optional[bool] = None) -> str:
    """
    한글 2024 구버전을 설치하고 설치된 버전 문자열을 반환합니다.
    - 기본(use_msi_silent=True): Install\\Hwp130.msi 무인 설치 (재부팅 억제, 가장 빠르고 안정적)
    - 폴백(MSI 실패 또는 use_msi_silent=False): Install.exe 실행 후 UIA 마법사 자동 진행
    """
    if not HWP2024_INSTALL_EXE.exists() and not HWP2024_MSI.exists():
        raise FileNotFoundError(
            f"한글 2024 설치 파일을 찾을 수 없습니다: {HWP2024_INSTALL_EXE} / {HWP2024_MSI}"
        )

    if use_msi_silent is None:
        # Hwp130.msi 단독 실행은 한컴 커스텀 프로퍼티 검증으로 rc=1603이 발생하므로 Install.exe를 기본 사용
        use_msi_silent = os.environ.get("PSI_HWP_USE_MSI", "0") == "1"

    if is_hwp_installed():
        ver = get_hwp2024_version()
        print(f">>> [HWP 설치] 이미 한글 설치됨 (버전={ver!r}) -> 설치 생략")
        return ver

    # 1) MSI 무인 설치 우선 시도
    if use_msi_silent and HWP2024_MSI.exists():
        cmd = [
            "msiexec",
            "/i",
            str(HWP2024_MSI),
            f"ECDATA={HWP2024_ECDATA}",
            "LEVELOPTION=2",
            "NORESTART=1",
            "DISABLEHANCOMIME=1",
            "REBOOT=ReallySuppress",
            "/qn",
        ]
        print(f">>> [HWP 설치] MSI 무인 설치 시작: {HWP2024_MSI}")
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="cp949", errors="replace", timeout=timeout)
        print(f">>> [HWP 설치] msiexec 종료 코드: {res.returncode}")
        if res.returncode in (0, 3010):
            deadline = time.time() + 30.0
            while time.time() < deadline:
                if is_hwp_installed():
                    ver = get_hwp2024_version()
                    print(f">>> [HWP 설치] 한글 2024 MSI 무인 설치 완료 (버전={ver!r})")
                    return ver
                time.sleep(1.0)
        else:
            print(
                f">>> [HWP 설치] MSI 무인 설치 비정상 종료(rc={res.returncode}) -> Install.exe 폴백 시도"
            )

    # 2) Install.exe GUI 마법사 폴백
    if not HWP2024_INSTALL_EXE.exists():
        raise HwpControlError(f"Install.exe가 존재하지 않아 폴백 설치 불가: {HWP2024_INSTALL_EXE}")

    print(f">>> [HWP 설치] Install.exe 실행: {HWP2024_INSTALL_EXE}")
    proc = subprocess.Popen([str(HWP2024_INSTALL_EXE)], cwd=str(HWP2024_INSTALLER_DIR))
    _drive_wix_install_wizard(proc, timeout=timeout)

    if not is_hwp_installed():
        raise HwpControlError("한글 2024 설치 프로세스 종료 후에도 설치 상태가 감지되지 않습니다.")

    ver = get_hwp2024_version()
    print(f">>> [HWP 설치] 한글 2024 설치 완료 (버전={ver!r})")
    return ver


def uninstall_all_hwp(timeout: float = 300.0) -> None:
    """
    PC에 설치된 모든 한컴오피스 한글 본체를 재부팅 없이 완전히 제거합니다.
    (테스트 시작 전 사전 정리 및 테스트 종료 후 원복에 공용 사용)
    """
    if not is_hwp_installed():
        print(">>> [HWP 제거] 한컴오피스 한글 미설치 상태 확인 완료")
        return

    print(f">>> [HWP 제거] 한글 제거 시작 (감지 항목: {get_installed_hwp_entries()})")
    _kill_processes_by_names(
        ("Hwp.exe", "HncUpdater.exe", "HncUpdate.exe", "HncUpdateTray.exe", "HncAutoUpdate.exe", "Install_UI.exe")
    )
    time.sleep(1.0)

    tried_codes = set()
    entries = get_installed_hwp_entries()

    # 1) 레지스트리 등록 항목별 MSI 무인 제거 우선
    for entry in entries:
        code = entry.get("product_code", "")
        if code and code.upper() not in tried_codes:
            tried_codes.add(code.upper())
            cmd = ["msiexec", "/x", code, "REBOOT=ReallySuppress", "/qn"]
            print(f">>> [HWP 제거] MSI 무인 제거 실행: {entry['display_name']} ({code})")
            res = subprocess.run(cmd, capture_output=True, text=True, encoding="cp949", errors="replace", timeout=timeout)
            print(f">>> [HWP 제거] msiexec /x 종료 코드: {res.returncode}")

    # 2) 기본 HWP 2024 ProductCode 폴백
    if is_hwp_installed() and HWP2024_PRODUCT_CODE.upper() not in tried_codes:
        tried_codes.add(HWP2024_PRODUCT_CODE.upper())
        cmd = ["msiexec", "/x", HWP2024_PRODUCT_CODE, "REBOOT=ReallySuppress", "/qn"]
        print(f">>> [HWP 제거] 기본 ProductCode MSI 무인 제거 시도: {HWP2024_PRODUCT_CODE}")
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="cp949", errors="replace", timeout=timeout)
        print(f">>> [HWP 제거] 기본 ProductCode msiexec /x 종료 코드: {res.returncode}")

    # 3) UninstallString (Install_UI.exe /uninstall ...) UIA 제거 폴백
    if is_hwp_installed():
        for entry in get_installed_hwp_entries():
            ustr = entry.get("uninstall_string", "")
            if not ustr or "msiexec" in ustr.lower():
                continue
            print(f">>> [HWP 제거] UninstallString 폴백 실행: {ustr}")
            proc = subprocess.Popen(ustr, shell=True)
            deadline = time.time() + 180.0
            while time.time() < deadline:
                proc_map = dict(_list_running_processes())
                procs = list(proc_map.values())
                alive = (proc.poll() is None) or any(p in ("install_ui", "setup") for p in procs)
                if not alive and not is_hwp_installed():
                    break
                for w in _enum_visible_top_windows():
                    pname = proc_map.get(w["pid"], "")
                    if _is_excluded_window(w["title"], pname):
                        continue
                    tl = w["title"].lower()
                    if not any(k in tl for k in ("한컴", "한글", "hancom", "hwp", "제거", "삭제")):
                        continue
                    body, all_buttons = _extract_window_texts_and_buttons(w["hwnd"])
                    buttons = _filter_out_titlebar_buttons(all_buttons, allow_close=False)
                    if not buttons:
                        continue
                    if _is_reboot_dialog(w["title"], body):
                        hit = _match_button(buttons, ("아니오", "나중에", "취소", "No"))
                    else:
                        hit = _match_button(buttons, ("제거", "삭제", "예", "확인", "다음", "완료", "마침"))
                    if hit:
                        print(f">>> [HWP 제거] 창({w['title']!r}) 버튼 클릭: {hit[0]!r}")
                        _click_uia_button(hit[1])
                        time.sleep(1.0)
                time.sleep(1.0)

    # 4) 공식 제거 도구(HOffice2024_Delete.exe) 폴백
    if is_hwp_installed() and HWP2024_DELETE_EXE.exists():
        print(f">>> [HWP 제거] HOffice2024_Delete.exe 폴백 실행: {HWP2024_DELETE_EXE}")
        proc = subprocess.Popen([str(HWP2024_DELETE_EXE)], cwd=str(HWP2024_DELETE_EXE.parent))
        deadline = time.time() + 180.0
        while time.time() < deadline and proc.poll() is None:
            for w in _enum_visible_top_windows():
                if w["pid"] != proc.pid:
                    continue
                body, buttons = _extract_window_texts_and_buttons(w["hwnd"])
                if _is_reboot_dialog(w["title"], body):
                    hit = _match_button(buttons, ("아니오", "취소", "No", "닫기"))
                else:
                    hit = _match_button(buttons, ("제거", "삭제", "예", "확인", "다음", "완료", "마침", "닫기"))
                if hit:
                    _click_uia_button(hit[1])
                    time.sleep(0.8)
            time.sleep(1.0)

    # 5) 제거 완료 최종 폴링
    deadline = time.time() + 30.0
    while time.time() < deadline:
        if not is_hwp_installed():
            print(">>> [HWP 제거] 한컴오피스 한글 완전 제거 확인 완료")
            return
        time.sleep(1.0)

    raise HwpControlError(
        f"한컴오피스 한글 제거 실패: 잔여 항목={get_installed_hwp_entries()}, "
        f"잔여 실행파일={find_hwp_executables()}"
    )


def ensure_hwp_not_installed(timeout: float = 300.0) -> None:
    """테스트 시작/종료 시 한글이 설치되어 있으면 제거하여 미설치 상태를 보장합니다."""
    if is_hwp_installed():
        print(">>> [HWP 상태 준비] 기존 한글 설치 감지 -> 제거 후 진행")
        uninstall_all_hwp(timeout=timeout)
    assert not is_hwp_installed(), "한컴오피스 한글 미설치 상태 보장에 실패했습니다."


def ensure_hwp2024_outdated_installed(force_reinstall: bool = False, timeout: float = 420.0) -> str:
    """
    한글 2024 구버전 설치 상태를 보장합니다.
    force_reinstall=True이면 기존 설치를 제거한 뒤 구버전 설치 파일로 재설치합니다.
    """
    if force_reinstall and is_hwp_installed():
        print(">>> [HWP 상태 준비] 구버전 재설치를 위해 기존 한글 2024 제거 시작")
        uninstall_all_hwp(timeout=300.0)
    return install_hwp2024(timeout=timeout)


# =============================================================================
# 조치 방식 1: 한컴 업데이터 열기 (flagCode 134217728 = ON)
# =============================================================================


def find_hancom_updater_window() -> Optional[Dict[str, Any]]:
    """현재 데스크톱에 열려 있는 한컴 업데이터 창 정보({hwnd, pid, title, process}) 탐색"""
    proc_map = dict(_list_running_processes())
    for w in _enum_visible_top_windows():
        pname = proc_map.get(w["pid"], "")
        title_l = w["title"].lower()
        if any(pname.startswith(pref) for pref in _UPDATER_PROCESS_PREFIXES):
            return {**w, "process": pname}
        if any(kw in title_l for kw in _UPDATER_TITLE_KEYWORDS):
            if "chrome" not in pname and "takeeper" not in pname:
                return {**w, "process": pname}
    return None


def wait_for_hancom_updater(timeout: float = 45.0) -> Dict[str, Any]:
    """PSI '조치' 클릭 후 한컴 업데이터 창이 실행될 때까지 대기"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        win_info = find_hancom_updater_window()
        if win_info is not None:
            print(
                f">>> [한컴 업데이터] 실행 감지: title={win_info['title']!r}, "
                f"process={win_info['process']!r}, pid={win_info['pid']}"
            )
            return win_info
        time.sleep(0.5)
    raise TimeoutError(f"한컴 업데이터 창 실행 대기 시간 초과({timeout}s)")


def close_hancom_updater(timeout: float = 15.0) -> None:
    """실행 중인 한컴 업데이터 창을 업데이트 미진행 상태로 안전하게 종료"""
    win_info = find_hancom_updater_window()
    if win_info is not None:
        _, buttons = _extract_window_texts_and_buttons(win_info["hwnd"])
        hit = _match_button(buttons, ("취소", "닫기", "종료", "Cancel", "Close"))
        if hit:
            print(f">>> [한컴 업데이터] 종료 버튼 클릭: {hit[0]!r}")
            _click_uia_button(hit[1])
            time.sleep(0.8)
        if win32gui.IsWindow(win_info["hwnd"]):
            try:
                win32gui.PostMessage(win_info["hwnd"], win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass
            time.sleep(0.8)
            # 종료 확인 팝업이 뜬 경우 '예'/'확인' 클릭
            for w in _enum_visible_top_windows():
                if w["pid"] == win_info["pid"]:
                    _, pop_btns = _extract_window_texts_and_buttons(w["hwnd"])
                    pop_hit = _match_button(pop_btns, ("예", "확인", "종료", "Yes"))
                    if pop_hit:
                        _click_uia_button(pop_hit[1])
                        time.sleep(0.5)

    deadline = time.time() + timeout
    while time.time() < deadline:
        if find_hancom_updater_window() is None:
            break
        time.sleep(0.4)

    _kill_processes_by_names(("HncUpdater.exe", "HncUpdate.exe", "HncUpdateTray.exe", "HncAutoUpdate.exe"))
    time.sleep(0.5)
    print(">>> [한컴 업데이터] 종료 완료")


def run_hancom_updater_patch(timeout: float = 600.0) -> Dict[str, Any]:
    """
    열려 있는 한컴 업데이터(HncUpdater.exe) 창을 통해 실제 한글 2024 업데이트를 완료까지 진행합니다.
    - 업데이터 자체 업데이트(재실행) 후 본체 패치 설치까지 이어서 자동 처리합니다.
    - 재시작/재부팅 안내가 출력되면 반드시 '아니오' / '나중에'를 클릭해 PC 재부팅을 방지합니다.
    """
    before_ver = get_hwp2024_version()
    before_tuple = parse_version_tuple(before_ver)
    wait_for_hancom_updater(timeout=45.0)
    saw_reboot_prompt = False
    saw_completed = False
    deadline = time.time() + timeout
    idle_since: Optional[float] = None
    last_logged_body: Dict[int, str] = {}

    while time.time() < deadline:
        cur = find_hancom_updater_window()
        target_windows: List[Dict[str, Any]] = []
        if cur is not None:
            target_windows.append(cur)
        for w in _enum_visible_top_windows():
            if cur and w["hwnd"] == cur["hwnd"]:
                continue
            tl = w["title"].lower()
            if any(k in tl for k in ("한컴", "한글", "업데이트", "패치", "hwp", "hancom")):
                if (
                    "내pc보안점검" not in tl
                    and "chrome" not in tl
                    and "edge" not in tl
                    and "antigravity" not in tl
                    and "파일 탐색기" not in tl
                ):
                    target_windows.append(w)

        if not target_windows:
            cur_tuple = parse_version_tuple(get_hwp2024_version())
            version_bumped = bool(before_tuple and cur_tuple and cur_tuple > before_tuple)
            grace = 5.0 if (saw_completed or version_bumped) else 20.0
            if idle_since is None:
                idle_since = time.time()
            elif time.time() - idle_since >= grace:
                break
            time.sleep(1.0)
            continue

        idle_since = None
        for w in target_windows:
            body, buttons = _extract_window_texts_and_buttons(w["hwnd"])
            if not buttons:
                continue

            body_sig = body.replace("\r", " ").replace("\n", " | ")[:220]
            if last_logged_body.get(w["hwnd"]) != body_sig:
                last_logged_body[w["hwnd"]] = body_sig
                btn_names = [nm for nm, _ in buttons]
                print(
                    f">>> [한컴 업데이터] 화면 감지: title={w['title']!r}, "
                    f"buttons={btn_names}, body={body_sig!r}"
                )

            if _is_reboot_dialog(w["title"], body):
                saw_reboot_prompt = True
                hit = _match_button(buttons, ("아니오", "나중에", "나중에 다시 시작", "취소", "No", "닫기"))
                if hit:
                    print(f">>> [한컴 업데이터] 재부팅 안내 감지 -> '{hit[0]}' 클릭 (재부팅 안 함)")
                    _click_uia_button(hit[1])
                    time.sleep(1.0)
                continue

            # 한컴 업데이트 서버 연결 오류 감지 시 무한 재시도 방지 및 즉시 종료
            if "업데이트 서버에 연결할 수 없습니다" in body:
                close_hancom_updater()
                raise HwpControlError(f"한컴 업데이터 서버 연결 실패: {body_sig}")

            # 업데이트 완료 또는 최신 상태 안내 (단, '최신 버전이 아닙니다' 문구는 제외!)
            is_not_latest_msg = "최신 버전이 아닙니다" in body
            is_done_msg = (not is_not_latest_msg) and any(
                k in body
                for k in (
                    "업데이트가 완료",
                    "업데이트를 완료",
                    "설치가 완료",
                    "최신 버전입니다",
                    "업데이트할 항목이 없",
                    "설치할 업데이트가 없",
                    "최신 상태입니다",
                )
            )
            if is_done_msg:
                saw_completed = True
                hit = _match_button(buttons, ("완료", "마침", "확인", "닫기", "종료"))
                if hit:
                    print(f">>> [한컴 업데이터] 완료 버튼 클릭: {hit[0]!r}")
                    _click_uia_button(hit[1])
                    time.sleep(1.0)
                continue

            # 업데이트 진행 버튼 클릭 ('최소화'/'닫기'/'취소'는 절대 클릭하지 않음)
            action_buttons = [
                (nm, el)
                for nm, el in buttons
                if nm.strip() not in ("최소화", "닫기", "취소", "최대화", "복원")
            ]
            hit = _match_button(
                action_buttons,
                ("업데이트 설치", "업데이트", "설치", "시작", "다음", "계속", "예", "확인", "동의"),
            )
            if hit:
                print(f">>> [한컴 업데이터] 창({w['title']!r}) 버튼 클릭: {hit[0]!r}")
                _click_uia_button(hit[1])
                time.sleep(2.0)

        time.sleep(1.0)

    after_ver = get_hwp2024_version()
    print(
        f">>> [한컴 업데이터] 업데이트 흐름 종료: before={before_ver!r} -> after={after_ver!r}, "
        f"saw_reboot_prompt={saw_reboot_prompt}, saw_completed={saw_completed}"
    )
    return {
        "before_version": before_ver,
        "after_version": after_ver,
        "saw_reboot_prompt": saw_reboot_prompt,
    }


# =============================================================================
# 조치 방식 2: 에이전트로 패치 설치 (flagCode 134217728 = OFF, 디폴트)
# =============================================================================


def snapshot_window_hwnds() -> set:
    """현재 가시 최상위 창 HWND 스냅샷 반환 (신규 팝업/마법사 감지용)"""
    return {w["hwnd"] for w in _enum_visible_top_windows()}


_IGNORED_WIZARD_CLASSES = ("TApplication", "TWindowDisabler-Window")


def find_hwp_patch_wizard_window(baseline_hwnds: Optional[set] = None) -> Optional[Dict[str, Any]]:
    """
    에이전트가 실행한 한글 2024 패치 마법사 창 탐색.
    taKeeper / Chrome / VSCode 등 테스트 외 창과 Inno Setup 더미 창(TApplication 등)은 제외합니다.
    """
    proc_map = dict(_list_running_processes())
    excluded_procs = ("takeeper", "chrome", "msedge", "code", "antigravity", "powershell", "python")

    candidates: List[Dict[str, Any]] = []
    for w in _enum_visible_top_windows():
        if w["class_name"] in _IGNORED_WIZARD_CLASSES:
            continue
        pname = proc_map.get(w["pid"], "")
        if any(pname.startswith(ex) for ex in excluded_procs):
            continue
        title_l = w["title"].lower()
        is_new = baseline_hwnds is not None and w["hwnd"] not in baseline_hwnds
        has_kw = any(kw in title_l for kw in _PATCH_WIZARD_TITLE_KEYWORDS)
        is_installer_proc = any(
            k in pname for k in ("hwp", "hoffice", "hancom", "patch", "setup", "msiexec", "install")
        )
        if has_kw or (is_new and is_installer_proc):
            candidates.append({**w, "process": pname, "is_new": is_new})

    # 새로 뜬 실제 마법사 창(TWizardForm 등) 우선
    candidates.sort(key=lambda item: (not item["is_new"], 0 if item["class_name"] == "TWizardForm" else 1, item["hwnd"]))
    return candidates[0] if candidates else None


def wait_for_hwp_patch_wizard(
    baseline_hwnds: Optional[set] = None,
    timeout: float = 420.0,
) -> Dict[str, Any]:
    """에이전트 패치 수신(수백 MB 다운로드) 후 한글 2024 패치 마법사 창이 출력될 때까지 대기"""
    start_ts = time.time()
    deadline = start_ts + timeout
    last_log_ts = start_ts
    while time.time() < deadline:
        wiz = find_hwp_patch_wizard_window(baseline_hwnds=baseline_hwnds)
        if wiz is not None:
            elapsed = time.time() - start_ts
            print(
                f">>> [에이전트 패치] 한글 2024 패치 마법사 감지 ({elapsed:.1f}s): "
                f"title={wiz['title']!r}, process={wiz['process']!r}, pid={wiz['pid']}"
            )
            return wiz
        now = time.time()
        if now - last_log_ts >= 30.0:
            print(
                f">>> [에이전트 패치] 패치 다운로드 및 마법사 실행 대기 중... "
                f"({int(now - start_ts)}s / {int(timeout)}s)"
            )
            last_log_ts = now
        time.sleep(0.6)
    raise TimeoutError(f"한글 2024 패치 마법사 출력 대기 시간 초과({timeout}s)")


def _filter_out_titlebar_buttons(buttons: List[Tuple[str, Any]], allow_close: bool = False) -> List[Tuple[str, Any]]:
    """창 우상단 타이틀바 시스템 버튼(최소화/최대화/복원/닫기)을 제외해 오클릭을 방지합니다."""
    excluded = {"최소화", "최대화", "복원", "minimize", "maximize", "restore"}
    if not allow_close:
        excluded.update({"닫기", "close"})
    result: List[Tuple[str, Any]] = []
    for nm, el in buttons:
        norm = nm.strip().lower()
        if norm in excluded:
            continue
        try:
            aid = (el.element_info.automation_id or "").lower()
            if aid in ("minimize", "maximize", "close"):
                continue
        except Exception:
            pass
        result.append((nm, el))
    return result


def _win32_visible_child_texts(hwnd: int) -> List[str]:
    """Win32 EnumChildWindows로 가시 자식 컨트롤 텍스트를 직접 수집합니다 (UIA 지연/누락 폴백)."""
    texts: List[str] = []

    def _cb(ch, _):
        try:
            if not win32gui.IsWindowVisible(ch):
                return
            t = (win32gui.GetWindowText(ch) or "").strip()
            if t:
                texts.append(t)
        except Exception:
            pass

    try:
        win32gui.EnumChildWindows(hwnd, _cb, None)
    except Exception:
        pass
    return texts


def _win32_has_reboot_controls(hwnd: int) -> bool:
    """Win32 자식 컨트롤 텍스트 기준으로 재부팅 안내/라디오가 표시되어 있는지 확인합니다."""
    combined = "\n".join(_win32_visible_child_texts(hwnd)).lower()
    return any(kw in combined for kw in _REBOOT_PROMPT_KEYWORDS)


def _is_radio_selected(radio_el: Any) -> Optional[bool]:
    """UIA RadioButton의 실제 선택 상태를 반환합니다 (조회 불가 시 None)."""
    try:
        return bool(radio_el.is_selected())
    except Exception:
        pass
    try:
        return bool(radio_el.iface_selection_item.CurrentIsSelected)
    except Exception:
        pass
    try:
        return int(radio_el.get_toggle_state()) == 1
    except Exception:
        pass
    return None


def _ensure_radio_selected(radio_el: Any) -> bool:
    """라디오 버튼을 선택하고 실제 선택 상태 반영 여부를 확인합니다."""
    for attempt in range(3):
        if _is_radio_selected(radio_el) is True:
            return True
        if attempt == 0:
            try:
                radio_el.select()
            except Exception:
                _click_uia_button(radio_el)
        else:
            try:
                radio_el.click_input()
            except Exception:
                _click_uia_button(radio_el)
        time.sleep(0.35)
        if _is_radio_selected(radio_el) is True:
            return True
    # 일부 커스텀 컨트롤에서 상태 API가 None만 반환하는 경우에만 False가 아님으로 간주하지 않고 호출부에서 yes_radio로 교차 검증
    return _is_radio_selected(radio_el) is True


def _handle_reboot_ui(
    hwnd: int,
    title: str,
    body: str,
    buttons: List[Tuple[str, Any]],
    log_prefix: str,
) -> bool:
    """
    재부팅 안내 UI를 안전하게 '재부팅 안 함'으로 처리합니다.
    - Inno Setup 라디오 버튼('아니오, 나중에 컴퓨터를 다시 시작하겠습니다' + '종료/완료')과
      일반 예/아니오 대화상자('아니오' 버튼)를 모두 지원합니다.
    - UIA 본문·라디오명·Win32 자식 컨트롤 텍스트를 교차 검사하여 전환 중 오클릭(재부팅)을 원천 차단합니다.
    """
    radios = [(nm, el) for nm, el in buttons if el.element_info.control_type == "RadioButton"]
    radio_text = "\n".join(nm for nm, _ in radios)
    is_reboot = (
        _is_reboot_dialog(title, f"{body}\n{radio_text}")
        or _win32_has_reboot_controls(hwnd)
    )
    if not is_reboot:
        return False

    # 1) 라디오 버튼이 있는 Inno Setup 완료 화면 처리
    if radios:
        no_radio = _match_button(radios, ("아니오", "나중에", "no", "later"))
        yes_radio = _match_button(radios, ("예", "지금", "yes", "now"))
        if no_radio:
            print(f">>> [{log_prefix}] 재부팅 라디오 선택: {no_radio[0]!r} (재부팅 안 함)")
            selected_no = _ensure_radio_selected(no_radio[1])
            yes_still_selected = (
                yes_radio is not None and _is_radio_selected(yes_radio[1]) is True
            )
            if yes_still_selected or (not selected_no and _is_radio_selected(no_radio[1]) is False):
                print(
                    f">>> [{log_prefix}] 경고: '재부팅 안 함' 라디오 선택 미확인 "
                    f"(no={selected_no}, yes={yes_still_selected}) -> '종료' 클릭 보류 후 재시도"
                )
                time.sleep(0.5)
                return True

            time.sleep(0.4)
            finish_btns = _filter_out_titlebar_buttons(
                [(nm, el) for nm, el in buttons if el.element_info.control_type == "Button"],
                allow_close=False,
            )
            fin = _match_button(finish_btns, ("종료", "완료", "마침", "확인", "Finish", "OK"))
            if fin:
                print(f">>> [{log_prefix}] 재부팅 안 함 선택 검증 완료 -> '{fin[0]}' 클릭")
                _click_uia_button(fin[1])
                time.sleep(1.0)
            return True

    # 2) 일반 예/아니오 팝업 대화상자 처리
    real_btns = _filter_out_titlebar_buttons(
        [(nm, el) for nm, el in buttons if el.element_info.control_type == "Button"],
        allow_close=False,
    )
    no_hit = _match_button(real_btns, ("아니오", "나중에", "나중에 다시 시작", "No", "취소"))
    if no_hit:
        print(f">>> [{log_prefix}] 재부팅 안내 창({title!r}) 감지 -> '{no_hit[0]}' 클릭 (재부팅 미진행)")
        _click_uia_button(no_hit[1])
        time.sleep(1.0)
        return True

    # Win32에서는 재부팅 컨트롤이 감지되었으나 UIA 라디오/버튼이 아직 렌더링 중인 전환 과도기:
    # 절대 일반 '종료(F)'로 떨어지지 않도록 True를 반환해 다음 폴링에서 재검사
    print(f">>> [{log_prefix}] 재부팅 안내 감지(UIA 컨트롤 로딩 대기) -> 일반 종료 클릭 보류")
    time.sleep(0.6)
    return True


def cancel_hwp_patch_wizard(wizard_info: Dict[str, Any], timeout: float = 60.0) -> None:
    """실행 중인 한글 2024 패치 마법사(Inno Setup / HOffice2024Update 등)를 진행 중 '취소'하고 완전 종료 대기"""
    hwnd = wizard_info["hwnd"]
    pid = wizard_info["pid"]
    print(f">>> [에이전트 패치] 패치 마법사 진행 중 취소 시도: title={wizard_info['title']!r}, pid={pid}")

    deadline = time.time() + timeout
    last_sig: Dict[int, str] = {}

    while time.time() < deadline:
        running_pids = {p_id for p_id, _ in _list_running_processes()}
        # 대상 PID의 실제 가시 창 조회 (Inno Setup 더미 클래스 제외)
        pid_windows = [
            w
            for w in _enum_visible_top_windows()
            if w["pid"] == pid and w["class_name"] not in _IGNORED_WIZARD_CLASSES
        ]
        # 다른 PID로 뜬 취소 확인 팝업(#32770)도 함께 탐색
        for w in _enum_visible_top_windows():
            if w["pid"] != pid and w["class_name"] == "#32770":
                if any(k in w["title"] for k in ("설치", "패치", "한컴", "한글", "종료")):
                    pid_windows.append(w)

        if pid not in running_pids and not pid_windows:
            print(">>> [에이전트 패치] 패치 마법사 취소 및 프로세스 완전 종료 확인")
            time.sleep(1.0)
            return

        # 확인 팝업(#32770) 우선 정렬
        pid_windows.sort(key=lambda w: (0 if w["class_name"] == "#32770" else 1))

        for w in pid_windows:
            body, all_buttons = _extract_window_texts_and_buttons(w["hwnd"])
            buttons = _filter_out_titlebar_buttons(all_buttons, allow_close=False)
            sig = f"{w['title']}|{[nm for nm, _ in buttons]}|{body[:120]}"
            if last_sig.get(w["hwnd"]) != sig:
                last_sig[w["hwnd"]] = sig
                print(
                    f">>> [에이전트 패치 취소] 창 감지: hwnd={w['hwnd']}, cls={w['class_name']!r}, "
                    f"title={w['title']!r}, buttons={[nm for nm, _ in buttons]}"
                )

            if not buttons:
                continue

            # 1) 취소/종료 확인 팝업(#32770 또는 확인 문구 포함) -> '예'/'확인' 클릭
            is_confirm_popup = (
                w["class_name"] == "#32770"
                or any(
                    k in body
                    for k in ("취소하시겠습니까", "중단하시겠습니까", "끝내시겠습니까", "종료하시겠습니까", "완료되지 않았습니다")
                )
            )
            if is_confirm_popup:
                confirm_hit = _match_button(buttons, ("예", "확인", "마침", "완료", "Yes", "OK", "Finish"))
                if confirm_hit:
                    print(f">>> [에이전트 패치] 취소 확인 창({w['title']!r}) 버튼 클릭: {confirm_hit[0]!r}")
                    _click_uia_button(confirm_hit[1])
                    time.sleep(0.8)
                    break
                continue

            # 2) 메인 마법사 창(TWizardForm)에서 '취소' 버튼 클릭
            cancel_hit = _match_button(buttons, ("취소", "Cancel"))
            if cancel_hit:
                print(f">>> [에이전트 패치] 패치 마법사 '{cancel_hit[0]}' 클릭")
                _click_uia_button(cancel_hit[1])
                time.sleep(0.8)
                break

            # 3) 취소 완료 화면('마침'/'확인'만 남은 경우)
            done_hit = _match_button(buttons, ("마침", "완료", "확인", "Finish", "OK"))
            if done_hit:
                print(f">>> [에이전트 패치] 취소 후 종료 버튼 클릭: {done_hit[0]!r}")
                _click_uia_button(done_hit[1])
                time.sleep(0.8)
                break

        time.sleep(0.5)

    raise TimeoutError(f"패치 마법사 취소 후 종료 대기 시간 초과({timeout}s)")


def complete_hwp_patch_wizard_without_reboot(
    wizard_info: Dict[str, Any],
    timeout: float = 600.0,
) -> Dict[str, Any]:
    """
    한글 2024 패치 마법사를 완료까지 진행하고,
    패치 완료 후 재부팅 안내(라디오 버튼 또는 예/아니오 팝업)가 출력되면
    반드시 '아니오(재부팅 미진행)'를 선택합니다.
    """
    before_ver = get_hwp2024_version()
    pid = wizard_info["pid"]
    saw_reboot_prompt = False
    deadline = time.time() + timeout
    gone_since: Optional[float] = None
    last_sig: Dict[int, str] = {}
    empty_finish_seen_at: Dict[int, float] = {}

    print(f">>> [에이전트 패치] 패치 마법사 설치 완료 진행 시작 (사전 버전={before_ver!r}, pid={pid})")
    while time.time() < deadline:
        cur_windows = [
            w
            for w in _enum_visible_top_windows()
            if w["class_name"] not in _IGNORED_WIZARD_CLASSES
            and (
                w["pid"] == pid
                or (
                    any(k in w["title"].lower() for k in ("한컴", "한글", "hwp", "패치", "재부팅", "다시 시작"))
                    and "내pc보안점검" not in w["title"].lower()
                    and "chrome" not in w["title"].lower()
                    and "edge" not in w["title"].lower()
                    and "antigravity" not in w["title"].lower()
                    and "파일 탐색기" not in w["title"].lower()
                )
            )
        ]

        if not cur_windows:
            if gone_since is None:
                gone_since = time.time()
            elif time.time() - gone_since >= 4.0:
                break
            time.sleep(1.0)
            continue

        gone_since = None
        # 팝업(#32770) 우선 처리
        cur_windows.sort(key=lambda w: (0 if w["class_name"] == "#32770" else 1))

        for w in cur_windows:
            body, all_buttons = _extract_window_texts_and_buttons(w["hwnd"])
            buttons = _filter_out_titlebar_buttons(all_buttons, allow_close=False)
            # 추출 중인 개별 파일명 변경마다 로그가 반복 찍히지 않도록 (창 제목, 버튼 목록, 첫 줄 단계명) 기준으로만 로깅
            stage_line = (body.splitlines()[0].strip() if body else "")[:80]
            sig = f"{w['title']}|{[nm for nm, _ in buttons]}|{stage_line}"
            if last_sig.get(w["hwnd"]) != sig:
                last_sig[w["hwnd"]] = sig
                print(
                    f">>> [에이전트 패치] 화면 전환: title={w['title']!r}, "
                    f"stage={stage_line!r}, buttons={[nm for nm, _ in buttons]}"
                )

            if not buttons:
                continue

            # 1) 재부팅 안내(라디오 버튼 또는 예/아니오 팝업) 최우선 처리 -> 절대 재부팅 안 함
            if _handle_reboot_ui(w["hwnd"], w["title"], body, all_buttons, log_prefix="에이전트 패치"):
                saw_reboot_prompt = True
                break

            # 2) 약관 동의 라디오/체크박스가 있으면 동의 선택
            for nm, el in buttons:
                ct = el.element_info.control_type
                if ct in ("RadioButton", "CheckBox") and any(k in nm for k in ("동의합니다", "동의", "수락")) and "않" not in nm:
                    try:
                        if ct == "RadioButton":
                            el.select()
                        elif el.get_toggle_state() == 0:
                            el.toggle()
                        time.sleep(0.3)
                    except Exception:
                        pass

            # 3) 설치 진행/완료 버튼 클릭 ('취소' 및 타이틀바 '닫기' 제외)
            real_btns = [(nm, el) for nm, el in buttons if el.element_info.control_type == "Button"]
            hit = _match_button(
                real_btns,
                ("다음", "설치", "업데이트", "패치", "시작", "종료", "마침", "완료", "확인", "예", "Next", "Install", "Finish", "OK"),
            )
            if hit:
                # 완료/종료 버튼('종료(F)', '마침', '완료', 'Finish')은 Inno Setup 전환 과도기에
                # 재부팅 라디오('예, 지금 다시 시작합니다')보다 먼저 노출될 수 있으므로
                # 반드시 안정화 대기 후 UIA·Win32 재검사 통과 시에만 클릭합니다.
                hit_norm = hit[0].strip().lower()
                is_finish_btn = any(k in hit_norm for k in ("종료", "마침", "완료", "finish"))
                if is_finish_btn:
                    if not body.strip():
                        first_seen = empty_finish_seen_at.setdefault(w["hwnd"], time.time())
                        if time.time() - first_seen < 8.0:
                            print(
                                f">>> [에이전트 패치] 완료 화면 본문/라디오 로딩 대기 중 "
                                f"(버튼={hit[0]!r}, 본문 비어 있음) -> 클릭 보류"
                            )
                            time.sleep(1.0)
                            break

                    time.sleep(1.5)
                    body2, all_buttons2 = _extract_window_texts_and_buttons(w["hwnd"])
                    if _handle_reboot_ui(w["hwnd"], w["title"], body2, all_buttons2, log_prefix="에이전트 패치"):
                        saw_reboot_prompt = True
                        break
                    if _win32_has_reboot_controls(w["hwnd"]):
                        print(">>> [에이전트 패치] Win32 재부팅 컨트롤 감지 -> 일반 '종료' 클릭 차단")
                        break
                    buttons2 = _filter_out_titlebar_buttons(all_buttons2, allow_close=False)
                    real_btns2 = [(nm, el) for nm, el in buttons2 if el.element_info.control_type == "Button"]
                    hit2 = _match_button(real_btns2, ("종료", "마침", "완료", "Finish"))
                    if hit2 is None:
                        break
                    hit = hit2

                print(f">>> [에이전트 패치] 창({w['title']!r}) 버튼 클릭: {hit[0]!r}")
                _click_uia_button(hit[1])
                time.sleep(1.2)
                break

        time.sleep(1.0)

    after_ver = get_hwp2024_version()
    print(
        f">>> [에이전트 패치] 패치 마법사 종료: before={before_ver!r} -> after={after_ver!r}, "
        f"saw_reboot_prompt={saw_reboot_prompt}"
    )
    return {
        "before_version": before_ver,
        "after_version": after_ver,
        "saw_reboot_prompt": saw_reboot_prompt,
    }
