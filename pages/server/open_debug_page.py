"""
PSI 관리자 웹 콘솔 디버그 모드 (/openDebug) Playwright Page Object
- /openDebug 비밀번호 게이트 인증 (기본 pw: itstation)
- 상단 탭 '배포서버 옵션 관리' 진입
- flagCode 열 특정 코드(예: 134217728 - PC보안점검 조치 시 프로그램 자체 업데이트 진행) 상태 조회 및 ON/OFF 제어
  * 미적용(OFF): 백색 (bg-yellow/bg-blue/bg-red 클래스 없음)
  * ON 클릭(저장 전): 파란색 (bg-blue-*)
  * ON 저장 완료: 노란색 (bg-yellow-*)
  * OFF 클릭(저장 전): 빨간색 (bg-red-*)
  * OFF 저장 완료: 백색 (bg-yellow/bg-blue/bg-red 클래스 없음)
- preserve_deploy_option 컨텍스트 매니저로 테스트 종료/예외 시 원래 상태 자동 원복
"""

from __future__ import annotations

from contextlib import contextmanager
import time
from typing import Dict, Iterator, Optional, Tuple
from playwright.sync_api import Locator, Page

from pages.server.base_page import AdminBasePage


class AdminOpenDebugPage(AdminBasePage):
    """PSI 웹 관리자 콘솔 /openDebug (배포서버 옵션 관리) Page Object"""

    OPEN_DEBUG_URL = f"{AdminBasePage.BASE_URL}/openDebug"
    DEFAULT_DEBUG_PASSWORD = "itstation"

    # 배포서버 옵션 flagCode: PC보안점검 조치 시 해당 프로그램의 자체 업데이트를 진행하도록 설정
    FLAG_SELF_UPDATE_CODE = "134217728"
    FLAG_SELF_UPDATE_COL_IDX = 2  # 0: Code, 1: driveCode, 2: flagCode

    def __init__(self, page: Page):
        super().__init__(page)

    def goto_open_debug(self, debug_password: str = DEFAULT_DEBUG_PASSWORD, timeout: float = 30.0) -> None:
        """
        /openDebug 페이지로 이동하여 비밀번호 게이트(itstation)를 통과하고
        상단 '배포서버 옵션 관리' 탭이 노출될 때까지 대기합니다.
        로그인 직후 SPA가 /index 등으로 비동기 리다이렉트하는 경우 자동으로 /openDebug로 재이동합니다.
        """
        self.bring_to_front()
        tab_btn = self.page.get_by_role("button", name="배포서버 옵션 관리", exact=True).first
        deadline = time.time() + timeout
        did_admin_login = False
        last_goto_ts = 0.0
        last_debug_login_ts = 0.0

        while time.time() < deadline:
            cur_url = self.page.url or ""

            # 1) 이미 디버그 모드 진입 완료 상태
            try:
                if "/openDebug" in cur_url and tab_btn.is_visible():
                    self.wait_for_loading_clear(timeout=10.0)
                    return
            except Exception:
                pass

            # 2) 로그인 직후 /index 등으로 리다이렉트됐거나 아직 /openDebug가 아니면 재이동
            if "/openDebug" not in cur_url:
                if time.time() - last_goto_ts >= 1.5:
                    print(f">>> [관리자 웹] {self.OPEN_DEBUG_URL} 이동 중... (현재 URL={cur_url!r})")
                    self.page.goto(self.OPEN_DEBUG_URL, wait_until="domcontentloaded", timeout=15000)
                    last_goto_ts = time.time()
                    self.page.wait_for_timeout(600)
                else:
                    self.page.wait_for_timeout(200)
                continue

            # 3) 관리자 세션 만료로 기본 로그인 화면(id+pw 입력)으로 튕긴 경우 재로그인
            try:
                id_input = self.page.locator("input[type='text']").first
                pw_input = self.page.locator("input[type='password']").first
                if (
                    not did_admin_login
                    and id_input.count() > 0
                    and id_input.is_visible()
                    and pw_input.count() > 0
                    and pw_input.is_visible()
                ):
                    did_admin_login = True
                    print(">>> [관리자 웹] /openDebug 진입 전 관리자 세션 재로그인 수행")
                    self.login()
                    self.page.wait_for_timeout(1000)
                    self.page.goto(self.OPEN_DEBUG_URL, wait_until="domcontentloaded", timeout=15000)
                    last_goto_ts = time.time()
                    continue
            except Exception:
                pass

            # 4) /openDebug 비밀번호 게이트(#loginPassword) 처리
            try:
                debug_pw = self.page.locator("#loginPassword, input[type='password']").first
                if debug_pw.count() > 0 and debug_pw.is_visible():
                    body_txt = (self.page.locator("body").inner_text() or "").strip()
                    if "디버그 모드" in body_txt and (time.time() - last_debug_login_ts >= 2.5):
                        last_debug_login_ts = time.time()
                        print(">>> [관리자 웹] /openDebug 디버그 비밀번호 입력 및 로그인...")
                        self.page.wait_for_timeout(300)
                        debug_pw.click()
                        debug_pw.fill(debug_password)
                        if debug_pw.input_value() != debug_password:
                            debug_pw.type(debug_password, delay=30)
                        login_btn = self.page.locator("button:has-text('로그인')").first
                        if login_btn.count() > 0 and login_btn.is_visible():
                            login_btn.click()
                        else:
                            debug_pw.press("Enter")
                        self.page.wait_for_timeout(800)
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

        # Tailwind 클래스가 아닌 인라인/RGB 색상 폴백 판별
        if bg_l and bg_l not in ("rgba(0, 0, 0, 0)", "transparent", "rgb(255, 255, 255)"):
            # oklch / rgb 판별 (노랑/파랑/빨강)
            if "oklch" in bg_l:
                # hue 각도 추출: oklch(L C H)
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

        # 확인/알림 모달 처리 (최대 2단계; 하단 고정 div.fixed '저장' 바 오클릭 방지를 위해 '저장' 제외)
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

    def get_self_update_option_state(self) -> Dict[str, str]:
        """flagCode 134217728 (자체 업데이트 진행 설정)의 현재 셀 상태 조회"""
        self.open_deploy_options_tab()
        info = self.get_option_cell_info(self.FLAG_SELF_UPDATE_CODE, self.FLAG_SELF_UPDATE_COL_IDX)
        print(
            f">>> [관리자 웹 /openDebug] flagCode {self.FLAG_SELF_UPDATE_CODE} 현재 상태: "
            f"color={info['color']!r}, text={info['text']!r}, class={info['className']!r}"
        )
        return info

    def is_self_update_enabled(self) -> bool:
        """flagCode 134217728이 현재 적용(노란색, ON) 상태인지 반환"""
        info = self.get_self_update_option_state()
        return info["color"] == "yellow"

    def set_self_update_option(self, enabled: bool, timeout: float = 10.0) -> Tuple[str, str, str]:
        """
        flagCode 134217728(PC보안점검 조치 시 자체 업데이트 진행)을 ON(노란색) 또는 OFF(백색)으로 설정합니다.
        반환값: (변경 전 색상, 클릭 직후 저장 전 색상, 저장 후 최종 색상)
        - 이미 목표 상태이면 (현재색, 현재색, 현재색)을 반환합니다.
        """
        self.open_deploy_options_tab()
        before = self.get_option_cell_info(self.FLAG_SELF_UPDATE_CODE, self.FLAG_SELF_UPDATE_COL_IDX)
        before_color = before["color"]
        target_final_color = "yellow" if enabled else "white"
        expected_pending_color = "blue" if enabled else "red"

        if before_color == target_final_color:
            print(
                f">>> [관리자 웹 /openDebug] flagCode {self.FLAG_SELF_UPDATE_CODE} 이미 목표 상태"
                f"(enabled={enabled}, color={before_color}) -> 변경 생략"
            )
            return before_color, before_color, before_color

        cell = self._get_option_cell(self.FLAG_SELF_UPDATE_CODE, self.FLAG_SELF_UPDATE_COL_IDX)
        cell.scroll_into_view_if_needed()
        cell.click()
        self.page.wait_for_timeout(250)

        clicked_info = self.get_option_cell_info(self.FLAG_SELF_UPDATE_CODE, self.FLAG_SELF_UPDATE_COL_IDX)
        clicked_color = clicked_info["color"]
        print(
            f">>> [관리자 웹 /openDebug] flagCode {self.FLAG_SELF_UPDATE_CODE} 클릭 직후: "
            f"{before_color} -> {clicked_color} (기대={expected_pending_color}, class={clicked_info['className']!r})"
        )

        # 저장 버튼 클릭
        self._click_save_and_dismiss_modals()

        # 저장 후 최종 색상(노란색 또는 백색) 반영 대기
        deadline = time.time() + timeout
        final_color = clicked_color
        while time.time() < deadline:
            cur = self.get_option_cell_info(self.FLAG_SELF_UPDATE_CODE, self.FLAG_SELF_UPDATE_COL_IDX)
            final_color = cur["color"]
            if final_color == target_final_color:
                print(
                    f">>> [관리자 웹 /openDebug] flagCode {self.FLAG_SELF_UPDATE_CODE} 저장 완료: "
                    f"{before_color} -> {clicked_color} -> {final_color}"
                )
                return before_color, clicked_color, final_color
            self.page.wait_for_timeout(250)

        raise TimeoutError(
            f"/openDebug flagCode {self.FLAG_SELF_UPDATE_CODE} 저장 후 기대 색상({target_final_color!r}) "
            f"반영 시간 초과 (실제={final_color!r}, 클릭직후={clicked_color!r})"
        )

    @contextmanager
    def preserve_self_update_option(self) -> Iterator[bool]:
        """
        진입 시 flagCode 134217728의 원래 ON/OFF 상태를 백업하고,
        블록 종료 시(예외 발생 포함) 반드시 원래 상태로 원복합니다.
        """
        original_enabled = self.is_self_update_enabled()
        print(f">>> [관리자 웹 /openDebug] 원래 자체 업데이트 옵션(134217728) 백업: enabled={original_enabled}")
        try:
            yield original_enabled
        finally:
            try:
                print(
                    f">>> [관리자 웹 /openDebug] 자체 업데이트 옵션(134217728) 원복 시작: "
                    f"enabled={original_enabled}"
                )
                self.set_self_update_option(original_enabled)
            except Exception as exc:
                print(f">>> [경고] /openDebug 옵션 원복 중 오류: {exc}")
