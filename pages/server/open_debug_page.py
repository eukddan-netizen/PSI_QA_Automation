"""
PSI 관리자 웹 콘솔 디버그 모드 (/openDebug) Playwright Page Object
- /openDebug 비밀번호 게이트 인증 (기본 pw: itstation)
- 상단 탭 '배포서버 옵션 관리' 진입
- 테이블 컬럼 구조:
  * 0: Code, 1: driveCode, 2: flagCode, 3: flagCode2, 4: flagCode3,
    5: flagCode4, 6: flagCode5, 7: flagCode6, 8: flagCode7, 9: flagCode8, ...
- 지정 (code, col_idx) 셀의 상태 조회 및 ON/OFF 제어
  * 미적용(OFF): 백색 (bg-yellow/bg-blue/bg-red 클래스 없음)
  * ON 클릭(저장 전): 파란색 (bg-blue-*)
  * ON 저장 완료: 노란색 (bg-yellow-*)
  * OFF 클릭(저장 전): 빨간색 (bg-red-*)
  * OFF 저장 완료: 백색 (bg-yellow/bg-blue/bg-red 클래스 없음)
- preserve_deploy_options / preserve_self_update_option 컨텍스트 매니저로
  테스트 종료/예외 시 원래 상태 자동 원복
"""

from __future__ import annotations

from contextlib import contextmanager
import time
from typing import Dict, Iterator, List, Sequence, Tuple
from playwright.sync_api import Locator, Page

from pages.server.base_page import AdminBasePage


class AdminOpenDebugPage(AdminBasePage):
    """PSI 웹 관리자 콘솔 /openDebug (배포서버 옵션 관리) Page Object"""

    OPEN_DEBUG_URL = f"{AdminBasePage.BASE_URL}/openDebug"
    DEFAULT_DEBUG_PASSWORD = "itstation"

    # 배포서버 옵션 테이블 컬럼 인덱스
    COL_CODE = 0
    COL_DRIVE_CODE = 1
    COL_FLAG_CODE = 2
    COL_FLAG_CODE2 = 3
    COL_FLAG_CODE3 = 4
    COL_FLAG_CODE4 = 5
    COL_FLAG_CODE5 = 6
    COL_FLAG_CODE6 = 7

    # 4번 점검(한글 보안 패치) 옵션: PC보안점검 조치 시 해당 프로그램의 자체 업데이트를 진행하도록 설정
    FLAG_SELF_UPDATE_CODE = "134217728"
    FLAG_SELF_UPDATE_COL_IDX = COL_FLAG_CODE

    # 5번 점검(로그인 암호 안전성) 관련 배포서버 옵션
    # - flagCode(col 2) 256: PC보안점검 암호 저장 사용
    FLAG_SAVE_PASSWORD_CODE = "256"
    FLAG_SAVE_PASSWORD_COL_IDX = COL_FLAG_CODE

    # - flagCode6(col 7) 1: 보안점검 패스워드 제한 8자리 변경
    FLAG_PW_MIN_LEN_8_CODE = "1"
    FLAG_PW_MIN_LEN_8_COL_IDX = COL_FLAG_CODE6

    # - flagCode3(col 4) 1073741824: 보안점검 패스워드검사에서 아이디 포함여부 검사X
    FLAG_PW_SKIP_USERNAME_CODE = "1073741824"
    FLAG_PW_SKIP_USERNAME_COL_IDX = COL_FLAG_CODE3

    # - flagCode3(col 4) 67108864: 보안점검 패스워드 항목 조치 사용자 계정으로 변경 (Windows 로그인 옵션 열기)
    FLAG_PW_WIN_LOGIN_ACTION_CODE = "67108864"
    FLAG_PW_WIN_LOGIN_ACTION_COL_IDX = COL_FLAG_CODE3

    # 6번 점검(로그인 암호 분기별 변경) 관련 배포서버 옵션
    # - flagCode5(col 6) 8388608: 보안점검 패스워드 변경주기 반기로 변경 (OFF=90일/3개월, ON=180일/6개월)
    FLAG_PW_CYCLE_HALF_YEAR_CODE = "8388608"
    FLAG_PW_CYCLE_HALF_YEAR_COL_IDX = COL_FLAG_CODE5

    def __init__(self, page: Page):
        super().__init__(page)

    def goto_open_debug(self, debug_password: str = DEFAULT_DEBUG_PASSWORD, timeout: float = 40.0) -> None:
        """
        /openDebug 페이지로 이동하여 비밀번호 게이트(itstation)를 통과하고
        상단 '배포서버 옵션 관리' 탭이 노출될 때까지 대기합니다.
        - 로그인 직후 SPA가 /index 등으로 비동기 리다이렉트하는 경우 자동으로 /openDebug로 재이동합니다.
        - 장시간 실행으로 관리자 세션이 만료되어 /openDebug 로그인 후 /index로 튕기거나
          세션 만료 모달/로그인 화면이 노출되면 자동으로 관리자 재로그인(self.login) 후 재진입합니다.
        """
        self.bring_to_front()
        tab_btn = self.page.get_by_role("button", name="배포서버 옵션 관리", exact=True).first
        deadline = time.time() + timeout
        admin_relogins = 0
        debug_login_attempts = 0
        last_goto_ts = 0.0
        last_debug_login_ts = 0.0
        auth_modal_keywords = ("세션", "만료", "인증", "권한", "다시 로그인")

        while time.time() < deadline:
            cur_url = self.page.url or ""

            # 1) 이미 디버그 모드 진입 완료 상태
            try:
                if "/openDebug" in cur_url and tab_btn.is_visible():
                    self.wait_for_loading_clear(timeout=10.0)
                    return
            except Exception:
                pass

            # 2) 세션 만료/인증 필요 알림 모달이 뜬 경우 '확인' 클릭
            try:
                found_modal = self._find_visible_modal_and_button("확인")
                if found_modal is not None:
                    _, _, modal_text = found_modal
                    if any(k in modal_text for k in auth_modal_keywords):
                        print(f">>> [관리자 웹 /openDebug] 세션/인증 알림 모달 감지 -> 확인 클릭: {modal_text!r}")
                        self._click_modal_button("확인", timeout=3.0)
                        continue
            except Exception:
                pass

            # 3) 관리자 세션 만료로 기본 로그인 화면(id+pw 입력)으로 튕긴 경우 (URL 무관하게 우선 감지)
            try:
                id_input = self.page.locator("input[type='text']").first
                pw_input = self.page.locator("input[type='password']").first
                if (
                    admin_relogins < 2
                    and id_input.count() > 0
                    and id_input.is_visible()
                    and pw_input.count() > 0
                    and pw_input.is_visible()
                ):
                    admin_relogins += 1
                    debug_login_attempts = 0
                    print(
                        f">>> [관리자 웹] /openDebug 진입 전 관리자 세션 재로그인 수행 "
                        f"(url={cur_url!r}, {admin_relogins}/2)"
                    )
                    self.login()
                    self.page.wait_for_timeout(1000)
                    self.page.goto(self.OPEN_DEBUG_URL, wait_until="domcontentloaded", timeout=15000)
                    last_goto_ts = time.time()
                    deadline = max(deadline, time.time() + 25.0)
                    continue
            except Exception:
                pass

            # 4) 아직 /openDebug가 아니면 이동 (단, 이미 로그인된 /index에서 튕겼더라도 무조건 self.login() 호출하지 않음)
            if "/openDebug" not in cur_url:
                if debug_login_attempts >= 2 and admin_relogins < 1:
                    # 정말 세션이 끊겼는지 루트 페이지에서 로그인 폼 노출 여부 확인 후 필요 시에만 재로그인
                    admin_relogins += 1
                    debug_login_attempts = 0
                    try:
                        self.page.goto(self.LOGIN_URL, wait_until="domcontentloaded", timeout=15000)
                        self.page.wait_for_timeout(1200)
                        id_in = self.page.locator("input[type='text']").first
                        pw_in = self.page.locator("input[type='password']").first
                        if id_in.count() > 0 and id_in.is_visible() and pw_in.count() > 0 and pw_in.is_visible():
                            print(">>> [관리자 웹] /openDebug 반복 이탈 후 로그인 화면 확인 -> 관리자 재로그인 수행")
                            self.login()
                            self.page.wait_for_timeout(1200)
                    except Exception as exc:
                        print(f">>> [관리자 웹] 재로그인 확인 중 예외 무시: {exc}")

                if time.time() - last_goto_ts >= 1.5:
                    print(f">>> [관리자 웹] {self.OPEN_DEBUG_URL} 이동 중... (현재 URL={cur_url!r})")
                    try:
                        self.page.goto(self.OPEN_DEBUG_URL, wait_until="domcontentloaded", timeout=20000)
                    except Exception as exc:
                        print(f">>> [관리자 웹] /openDebug 이동 중 일시 오류(재시도): {exc}")
                    try:
                        self.page.wait_for_load_state("networkidle", timeout=5000)
                    except Exception:
                        pass
                    last_goto_ts = time.time()
                    self.page.wait_for_timeout(600)
                else:
                    self.page.wait_for_timeout(200)
                continue

            # 5) /openDebug 비밀번호 게이트(#loginPassword) 처리
            try:
                debug_pw = self.page.locator("#loginPassword, input[type='password']").first
                if debug_pw.count() > 0 and debug_pw.is_visible():
                    body_txt = (self.page.locator("body").inner_text() or "").strip()
                    if "디버그 모드" in body_txt and (time.time() - last_debug_login_ts >= 2.5):
                        # loginSync.dx / loginProjectInfo.ax 비동기 초기화 완료 대기 후 입력
                        try:
                            self.page.wait_for_load_state("networkidle", timeout=4000)
                        except Exception:
                            pass
                        last_debug_login_ts = time.time()
                        debug_login_attempts += 1
                        print(f">>> [관리자 웹] /openDebug 디버그 비밀번호 입력 및 로그인... ({debug_login_attempts}회)")
                        self.page.wait_for_timeout(400)
                        debug_pw.click()
                        debug_pw.fill(debug_password)
                        if debug_pw.input_value() != debug_password:
                            debug_pw.type(debug_password, delay=30)
                        login_btn = self.page.locator("button:has-text('로그인')").first
                        if login_btn.count() > 0 and login_btn.is_visible():
                            login_btn.click()
                        else:
                            debug_pw.press("Enter")
                        self.page.wait_for_timeout(1200)
                        self.wait_for_loading_clear(timeout=10.0)
                        continue
            except Exception:
                pass

            self.page.wait_for_timeout(250)

        raise TimeoutError(
            f"/openDebug 디버그 모드 진입 대기 시간 초과({timeout}s, url={self.page.url!r})"
        )

    def open_deploy_options_tab(self, debug_password: str = DEFAULT_DEBUG_PASSWORD) -> None:
        """/openDebug 내 상단 '배포서버 옵션 관리' 탭 클릭 및 옵션 테이블 로딩 대기"""
        self.goto_open_debug(debug_password=debug_password)
        tab_btn = self.page.get_by_role("button", name="배포서버 옵션 관리", exact=True).first
        tab_btn.wait_for(state="visible", timeout=10000)
        tab_btn.click()
        self.wait_for_loading_clear(timeout=10.0)
        self.page.locator("table tbody tr").first.wait_for(state="visible", timeout=10000)
        self.page.locator("button:text-is('저장')").first.wait_for(state="visible", timeout=10000)

    def _get_option_cell(self, code: str, col_idx: int) -> Locator:
        """배포서버 옵션 테이블에서 Code(0번 열)가 `code`인 행의 `col_idx`번째 td Locator 반환"""
        rows = self.page.locator("table tbody tr")
        count = rows.count()
        for i in range(count):
            row = rows.nth(i)
            first_td = row.locator("td").first
            if first_td.count() == 0:
                continue
            if (first_td.inner_text() or "").strip() == str(code):
                cell = row.locator("td").nth(col_idx)
                cell.wait_for(state="visible", timeout=5000)
                return cell
        raise LookupError(f"배포서버 옵션 관리 테이블에서 Code={code!r} 행을 찾을 수 없습니다.")

    @staticmethod
    def _classify_cell_color(cls_name: str, bg_color: str) -> str:
        """
        셀의 className과 computed backgroundColor를 분석해 시각적 상태 문자열을 반환합니다.
        - 'yellow': 적용됨(ON, bg-yellow-*)
        - 'blue': ON 선택됨(저장 대기, bg-blue-*)
        - 'red': OFF 선택됨(저장 대기, bg-red-*)
        - 'white': 미적용(OFF, 투명/백색)
        """
        cls_l = (cls_name or "").lower()
        bg_l = (bg_color or "").lower()
        if "bg-yellow" in cls_l or "bg-amber" in cls_l:
            return "yellow"
        if "bg-blue" in cls_l or "bg-sky" in cls_l or "bg-indigo" in cls_l:
            return "blue"
        if "bg-red" in cls_l or "bg-rose" in cls_l or "bg-pink" in cls_l:
            return "red"

        if bg_l and bg_l not in ("rgba(0, 0, 0, 0)", "transparent", "rgb(255, 255, 255)"):
            if "oklch" in bg_l:
                try:
                    parts = bg_l.split("(")[1].split(")")[0].split()
                    if len(parts) >= 3:
                        hue = float(parts[2])
                        if 60 <= hue <= 125:
                            return "yellow"
                        if 195 <= hue <= 285:
                            return "blue"
                        if hue <= 45 or hue >= 335:
                            return "red"
                except Exception:
                    pass
            elif bg_l.startswith("rgb"):
                try:
                    nums = [int(x.strip()) for x in bg_l.split("(")[1].split(")")[0].split(",")[:3]]
                    r, g, b = nums
                    if r > 200 and g > 200 and b < 190:
                        return "yellow"
                    if b > 190 and r < 200:
                        return "blue"
                    if r > 200 and g < 190 and b < 190:
                        return "red"
                except Exception:
                    pass
        return "white"

    def get_option_cell_info(
        self,
        code: str = FLAG_SELF_UPDATE_CODE,
        col_idx: int = FLAG_SELF_UPDATE_COL_IDX,
    ) -> Dict[str, str]:
        """지정된 옵션 셀의 텍스트, 클래스, 배경색, 상태색('white'/'blue'/'yellow'/'red') 반환"""
        cell = self._get_option_cell(code, col_idx)
        info = cell.evaluate(
            """(td) => ({
                text: (td.innerText || '').trim(),
                className: td.className || '',
                bgColor: getComputedStyle(td).backgroundColor || ''
            })"""
        )
        color = self._classify_cell_color(info["className"], info["bgColor"])
        info["color"] = color
        return info

    def _click_save_and_dismiss_modals(self) -> None:
        """하단/상단 '저장' 버튼 클릭 후 확인/완료 모달이 있으면 모두 처리"""
        save_btn = self.page.locator("button:text-is('저장')").first
        save_btn.wait_for(state="visible", timeout=5000)
        save_btn.scroll_into_view_if_needed()
        save_btn.click()
        self.page.wait_for_timeout(300)

        for idx in range(2):
            res = self._click_any_modal_button(
                ("확인", "예", "닫기"),
                timeout=3.0 if idx == 0 else 1.0,
                loading_timeout=10.0,
            )
            if res is None:
                break
            btn_label, modal_text = res
            print(
                f">>> [관리자 웹 /openDebug] 저장 모달 처리 ({idx + 1}): "
                f"'{btn_label}' 클릭 ({modal_text.replace(chr(10), ' | ')[:80]})"
            )
        self.wait_for_loading_clear(timeout=10.0)

    # ------------------------------------------------------------------
    # 범용 배포서버 옵션 조회 / 설정 / 백업·원복 메서드
    # ------------------------------------------------------------------
    def get_deploy_option_state(self, code: str, col_idx: int) -> Dict[str, str]:
        """임의의 (code, col_idx) 배포서버 옵션 셀의 현재 상태 조회"""
        self.open_deploy_options_tab()
        info = self.get_option_cell_info(code, col_idx)
        print(
            f">>> [관리자 웹 /openDebug] (col={col_idx}, code={code}) 현재 상태: "
            f"color={info['color']!r}, text={info['text']!r}"
        )
        return info

    def is_deploy_option_enabled(self, code: str, col_idx: int) -> bool:
        """지정된 (code, col_idx) 옵션이 현재 적용(노란색, ON) 상태인지 반환"""
        info = self.get_deploy_option_state(code, col_idx)
        return info["color"] == "yellow"

    def set_deploy_option(
        self,
        code: str,
        col_idx: int,
        enabled: bool,
        timeout: float = 10.0,
    ) -> Tuple[str, str, str]:
        """
        지정된 (code, col_idx) 배포서버 옵션을 ON(노란색) 또는 OFF(백색)으로 설정합니다.
        반환값: (변경 전 색상, 클릭 직후 저장 전 색상, 저장 후 최종 색상)
        - 이미 목표 상태이면 (현재색, 현재색, 현재색)을 반환합니다.
        """
        self.open_deploy_options_tab()
        before = self.get_option_cell_info(code, col_idx)
        before_color = before["color"]
        target_final_color = "yellow" if enabled else "white"
        expected_pending_color = "blue" if enabled else "red"

        if before_color == target_final_color:
            print(
                f">>> [관리자 웹 /openDebug] (col={col_idx}, code={code}, {before['text']!r}) "
                f"이미 목표 상태(enabled={enabled}, color={before_color}) -> 변경 생략"
            )
            return before_color, before_color, before_color

        cell = self._get_option_cell(code, col_idx)
        cell.scroll_into_view_if_needed()
        cell.click()
        self.page.wait_for_timeout(250)

        clicked_info = self.get_option_cell_info(code, col_idx)
        clicked_color = clicked_info["color"]
        print(
            f">>> [관리자 웹 /openDebug] (col={col_idx}, code={code}) 클릭 직후: "
            f"{before_color} -> {clicked_color} (기대={expected_pending_color}, class={clicked_info['className']!r})"
        )

        self._click_save_and_dismiss_modals()

        deadline = time.time() + timeout
        final_color = clicked_color
        while time.time() < deadline:
            cur = self.get_option_cell_info(code, col_idx)
            final_color = cur["color"]
            if final_color == target_final_color:
                print(
                    f">>> [관리자 웹 /openDebug] (col={col_idx}, code={code}) 저장 완료: "
                    f"{before_color} -> {clicked_color} -> {final_color}"
                )
                return before_color, clicked_color, final_color
            self.page.wait_for_timeout(250)

        raise TimeoutError(
            f"/openDebug (col={col_idx}, code={code}) 저장 후 기대 색상({target_final_color!r}) "
            f"반영 시간 초과 (실제={final_color!r}, 클릭직후={clicked_color!r})"
        )

    @contextmanager
    def preserve_deploy_options(
        self,
        options: Sequence[Tuple[str, int, str]],
    ) -> Iterator[Dict[Tuple[str, int], bool]]:
        """
        여러 배포서버 옵션 [(code, col_idx, label), ...]의 원래 ON/OFF 상태를 백업하고,
        블록 종료 시(예외 발생 포함) 반드시 모두 원래 상태로 원복합니다.
        """
        self.open_deploy_options_tab()
        originals: Dict[Tuple[str, int], bool] = {}
        for code, col_idx, label in options:
            info = self.get_option_cell_info(code, col_idx)
            is_on = info["color"] == "yellow"
            originals[(code, col_idx)] = is_on
            print(
                f">>> [관리자 웹 /openDebug] 원래 옵션 백업 [{label}] "
                f"(col={col_idx}, code={code}): enabled={is_on}"
            )
        try:
            yield originals
        finally:
            for code, col_idx, label in options:
                orig_enabled = originals[(code, col_idx)]
                try:
                    print(
                        f">>> [관리자 웹 /openDebug] 옵션 원복 [{label}] "
                        f"(col={col_idx}, code={code}) -> enabled={orig_enabled}"
                    )
                    self.set_deploy_option(code, col_idx, orig_enabled)
                except Exception as exc:
                    print(f">>> [경고] /openDebug 옵션 원복 중 오류 [{label}]: {exc}")

    # ------------------------------------------------------------------
    # 4번 점검(자체 업데이트) 기존 호환 래퍼 메서드
    # ------------------------------------------------------------------
    def get_self_update_option_state(self) -> Dict[str, str]:
        """flagCode 134217728 (자체 업데이트 진행 설정)의 현재 셀 상태 조회"""
        return self.get_deploy_option_state(self.FLAG_SELF_UPDATE_CODE, self.FLAG_SELF_UPDATE_COL_IDX)

    def is_self_update_enabled(self) -> bool:
        """flagCode 134217728이 현재 적용(노란색, ON) 상태인지 반환"""
        return self.is_deploy_option_enabled(self.FLAG_SELF_UPDATE_CODE, self.FLAG_SELF_UPDATE_COL_IDX)

    def set_self_update_option(self, enabled: bool, timeout: float = 10.0) -> Tuple[str, str, str]:
        """flagCode 134217728(PC보안점검 조치 시 자체 업데이트 진행) ON/OFF 설정"""
        return self.set_deploy_option(
            self.FLAG_SELF_UPDATE_CODE,
            self.FLAG_SELF_UPDATE_COL_IDX,
            enabled=enabled,
            timeout=timeout,
        )

    @contextmanager
    def preserve_self_update_option(self) -> Iterator[bool]:
        """flagCode 134217728 원래 상태 백업 및 종료 시 자동 원복"""
        opts: List[Tuple[str, int, str]] = [
            (self.FLAG_SELF_UPDATE_CODE, self.FLAG_SELF_UPDATE_COL_IDX, "자체 업데이트 진행"),
        ]
        with self.preserve_deploy_options(opts) as originals:
            yield originals[(self.FLAG_SELF_UPDATE_CODE, self.FLAG_SELF_UPDATE_COL_IDX)]
