"""
6. 로그인 암호 분기별 변경 여부 점검 전용 비밀번호 경과일(PasswordLastSet) 제어 컨트롤러
- Win32 NetUserGetInfo(level=1)를 통해 현재 로컬 계정의 정확한 암호 경과 시간(초/일)을 조회
- 과거 시각 주입 후 즉시 현재 시각 원복(Backdated PasswordLastSet) 기법:
  1) w32time(Windows Time) 일시 중지 (실행 중이었던 경우)
  2) Win32 SetSystemTime(UTC)으로 OS 시각을 '현재 - target_age'로 잠깐 이동
  3) `net user <username> <password>` 실행 -> SAM의 PasswordLastSet이 정확히 과거 시각으로 기록됨
  4) monotonic 경과 시간을 보정해 OS 시각을 즉시 실제 현재 시각으로 원복 (~0.5초 내 완료)
- 테스트 중 모든 PSI 점검·조치·관리자 웹 HTTPS 통신이 100% 정상 현재 시각에서 동작하며,
  종료 시(실패/중단 포함) 실제 현재 시각·w32time·기본 암호(47tfhn, 0일 경과)로 완전 원복합니다.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from datetime import datetime, timedelta, timezone
import subprocess
import time
from typing import Optional, Tuple

from tests.security_checks.check_05_로그인암호안전성.password_controller import (
    DEFAULT_TEST_PASSWORD,
    close_windows_settings,
    ensure_default_password,
    get_current_username,
    is_windows_settings_open,
    set_windows_password,
    wait_for_windows_settings,
)

SECONDS_PER_DAY = 86400

# 6번 테스트용 안전 암호 (9자 이상, 3종 조합, 사용자명 미포함)
# - 동일 암호 재사용 차단(32_0016) 및 연속 조치 시 서로 다른 암호 전환에 사용
CHECK06_SAFE_PW_A = "qweQWE!@#"
CHECK06_SAFE_PW_B = "asdASD123!"
CHECK06_SAFE_PW_C = "zxcZXC456@"


class _SYSTEMTIME(ctypes.Structure):
    _fields_ = [
        ("wYear", wintypes.WORD),
        ("wMonth", wintypes.WORD),
        ("wDayOfWeek", wintypes.WORD),
        ("wDay", wintypes.WORD),
        ("wHour", wintypes.WORD),
        ("wMinute", wintypes.WORD),
        ("wSecond", wintypes.WORD),
        ("wMilliseconds", wintypes.WORD),
    ]


class _USER_INFO_1(ctypes.Structure):
    _fields_ = [
        ("usri1_name", wintypes.LPWSTR),
        ("usri1_password", wintypes.LPWSTR),
        ("usri1_password_age", wintypes.DWORD),
        ("usri1_priv", wintypes.DWORD),
        ("usri1_home_dir", wintypes.LPWSTR),
        ("usri1_comment", wintypes.LPWSTR),
        ("usri1_flags", wintypes.DWORD),
        ("usri1_script_path", wintypes.LPWSTR),
    ]


_UF_DONT_EXPIRE_PASSWD = 0x10000

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_netapi32 = ctypes.WinDLL("netapi32", use_last_error=True)


def _set_system_time_utc(dt_utc: datetime) -> None:
    """Win32 SetSystemTime(UTC) 호출로 OS 시스템 시각을 설정합니다 (관리자 권한 필요)."""
    dt_utc = dt_utc.astimezone(timezone.utc)
    st = _SYSTEMTIME(
        wYear=dt_utc.year,
        wMonth=dt_utc.month,
        wDayOfWeek=0,
        wDay=dt_utc.day,
        wHour=dt_utc.hour,
        wMinute=dt_utc.minute,
        wSecond=dt_utc.second,
        wMilliseconds=dt_utc.microsecond // 1000,
    )
    ok = _kernel32.SetSystemTime(ctypes.byref(st))
    if not ok:
        err = ctypes.get_last_error()
        raise OSError(f"SetSystemTime({dt_utc.isoformat()}) 실패 (WinError={err})")


def get_password_info(username: Optional[str] = None) -> Tuple[int, bool]:
    """
    Win32 NetUserGetInfo(level=1)로 로컬 계정의 (암호 경과 초, PasswordNeverExpires 여부)를 반환합니다.
    """
    user = username or get_current_username()
    buf = ctypes.c_void_p()
    rc = _netapi32.NetUserGetInfo(None, ctypes.c_wchar_p(user), 1, ctypes.byref(buf))
    if rc != 0:
        raise RuntimeError(f"NetUserGetInfo({user!r}, level=1) 실패 (rc={rc})")
    try:
        info = ctypes.cast(buf, ctypes.POINTER(_USER_INFO_1)).contents
        age_sec = int(info.usri1_password_age)
        never_expires = bool(info.usri1_flags & _UF_DONT_EXPIRE_PASSWD)
        return age_sec, never_expires
    finally:
        _netapi32.NetApiBufferFree(buf)


def get_password_age_seconds(username: Optional[str] = None) -> int:
    """현재 로컬 계정의 마지막 암호 변경 경과 시간(초) 반환"""
    age_sec, _ = get_password_info(username=username)
    return age_sec


def get_password_age_days(username: Optional[str] = None) -> float:
    """현재 로컬 계정의 마지막 암호 변경 경과 일수(소수점 포함, 1일=86400초) 반환"""
    return get_password_age_seconds(username=username) / float(SECONDS_PER_DAY)


def _is_w32time_running() -> bool:
    try:
        res = subprocess.run(
            ["sc", "query", "w32time"],
            capture_output=True,
            text=True,
            encoding="cp949",
            errors="ignore",
            timeout=5,
        )
        return "RUNNING" in (res.stdout or "")
    except Exception:
        return False


def _control_w32time(start: bool) -> None:
    cmd = ["sc", "start" if start else "stop", "w32time"]
    try:
        subprocess.run(cmd, capture_output=True, timeout=10)
    except Exception:
        pass


def resync_windows_time(timeout: float = 10.0) -> None:
    """Windows Time(w32time) 서비스가 실행 중이면 시간 동기화를 시도합니다 (오류 무시)."""
    try:
        if _is_w32time_running():
            subprocess.run(
                ["w32tm", "/resync", "/nowait"],
                capture_output=True,
                timeout=timeout,
            )
    except Exception:
        pass


def set_password_age(
    days: int = 0,
    hours: int = 0,
    minutes: int = 0,
    password: Optional[str] = None,
    username: Optional[str] = None,
) -> float:
    """
    로컬 Windows 계정의 마지막 암호 변경 시각(PasswordLastSet)을 '현재 - (days, hours, minutes)'로 설정하고
    OS 시스템 시각은 즉시 실제 현재 시각으로 원복합니다.

    - days=0, hours=0, minutes=0인 경우 시각 이동 없이 `net user`만 실행해 0일 경과로 초기화합니다.
    - 반환값: 설정 후 실측된 암호 경과 일수(float).
    """
    user = username or get_current_username()
    pwd = DEFAULT_TEST_PASSWORD if password is None else password
    delta = timedelta(days=days, hours=hours, minutes=minutes)
    target_seconds = int(delta.total_seconds())

    if target_seconds <= 0:
        set_windows_password(pwd, username=user)
        age_days = get_password_age_days(username=user)
        print(
            f">>> [PasswordAgeController] 계정({user}) 암호 현재 시각 재설정 완료 "
            f"(경과={age_days:.4f}일)"
        )
        return age_days

    was_w32time_running = _is_w32time_running()
    if was_w32time_running:
        _control_w32time(start=False)
        time.sleep(0.2)

    real_utc_start = datetime.now(timezone.utc)
    mono_start = time.monotonic()
    shifted = False
    try:
        past_utc = real_utc_start - delta
        _set_system_time_utc(past_utc)
        shifted = True
        set_windows_password(pwd, username=user)
    finally:
        if shifted:
            elapsed = time.monotonic() - mono_start
            restored_utc = real_utc_start + timedelta(seconds=elapsed)
            _set_system_time_utc(restored_utc)
        if was_w32time_running:
            _control_w32time(start=True)

    actual_sec = get_password_age_seconds(username=user)
    actual_days = actual_sec / float(SECONDS_PER_DAY)
    drift = abs(actual_sec - target_seconds)
    print(
        f">>> [PasswordAgeController] 계정({user}) 과거 변경일 주입 완료: "
        f"목표={days}d {hours}h {minutes}m ({target_seconds}s) -> 실측={actual_days:.4f}일 ({actual_sec}s, 오차={drift}s)"
    )
    if drift > 120:
        raise RuntimeError(
            f"PasswordLastSet 과거 주입 오차가 과도합니다: 목표={target_seconds}s, 실측={actual_sec}s (오차={drift}s)"
        )
    return actual_days


def reset_password_and_age_to_default(username: Optional[str] = None) -> None:
    """기본 테스트 암호(47tfhn)로 현재 시각 재설정(0일 경과) 및 시간 동기화 복구"""
    ensure_default_password(username=username)
    resync_windows_time()


__all__ = [
    "CHECK06_SAFE_PW_A",
    "CHECK06_SAFE_PW_B",
    "CHECK06_SAFE_PW_C",
    "DEFAULT_TEST_PASSWORD",
    "SECONDS_PER_DAY",
    "close_windows_settings",
    "ensure_default_password",
    "get_current_username",
    "get_password_age_days",
    "get_password_age_seconds",
    "get_password_info",
    "is_windows_settings_open",
    "reset_password_and_age_to_default",
    "resync_windows_time",
    "set_password_age",
    "set_windows_password",
    "wait_for_windows_settings",
]
