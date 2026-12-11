"""
PSI 관리자 웹 콘솔 바이러스 백신 관리 (/pcsafeVirusVaccine) Playwright Page Object
- 등록된 지정 백신 목록 조회
- 백신 등록 ("AhnLab V3 Lite", "알약", "test" 등)
- 백신 선택 삭제 및 전체 초기화
- 지정 백신 목록 동기화(set_registered_vaccines) 및 원복 컨텍스트 매니저(preserve_vaccines)
"""

from contextlib import contextmanager
import time
from typing import Iterator, List
from playwright.sync_api import Page

from pages.server.base_page import AdminBasePage


class AdminPcsafeVirusVaccinePage(AdminBasePage):
    """PSI 웹 관리자 콘솔 /pcsafeVirusVaccine 지정 백신 관리 Page Object"""

    VIRUS_VACCINE_URL = f"{AdminBasePage.BASE_URL}/pcsafeVirusVaccine"

    def __init__(self, page: Page):
        super().__init__(page)

    def goto_virus_vaccine(self) -> None:
        """바이러스 백신 관리(/pcsafeVirusVaccine) 페이지로 이동 및 로딩 대기 (세션 만료 시 자동 재로그인)"""
        register_btn = self.page.get_by_role("button", name="등록", exact=True).first
        self.ensure_authenticated_page(
            target_url=self.VIRUS_VACCINE_URL,
            ready_locator=register_btn,
            timeout=15.0,
        )
        self.page.locator("table").first.wait_for(state="visible", timeout=10000)
        self.page.locator("text=/Total\\s+\\d+/").first.wait_for(state="visible", timeout=10000)
        self.wait_for_loading_clear(timeout=10.0)
        self._clear_blocking_modals()

    def _has_blocking_modal(self) -> bool:
        """현재 화면에 로딩이 아닌 가시 모달/백드롭 오버레이가 떠 있는지 확인"""
        overlays = self.page.locator("div.fixed.z-50, div.fixed[class*='bg-gray-'], div[role='dialog']")
        try:
            for i in range(overlays.count()):
                ov = overlays.nth(i)
                if not ov.is_visible():
                    continue
                txt = (ov.inner_text() or "").strip()
                if self._is_loading_text(txt) and ov.locator("button").count() == 0:
                    continue
                if not txt and not any((b.inner_text() or "").strip() for b in ov.locator("button").all()):
                    continue
                return True
        except Exception:
            pass
        return False

    def _clear_blocking_modals(self) -> None:
        """이전 작업 실패 등으로 남아 있는 확인/알림 모달 오버레이를 안전하게 정리"""
        if not self._has_blocking_modal():
            return

        print(
            f">>> [관리자 웹] 잔여 모달 오버레이 감지 -> 자동 정리 시도 "
            f"({self._describe_visible_overlays()})"
        )
        for _ in range(3):
            if not self._has_blocking_modal():
                return
            res = self._click_any_modal_button(
                ("취소", "닫기", "확인", "예"),
                timeout=1.5,
                loading_timeout=10.0,
            )
            if res is None:
                try:
                    self.page.keyboard.press("Escape")
                    self.page.wait_for_timeout(250)
                except Exception:
                    break
        if self._has_blocking_modal():
            print(">>> [관리자 웹] 잔여 모달 미해제 -> 페이지 새로고침으로 상태 복구")
            self.page.goto(self.VIRUS_VACCINE_URL, timeout=15000)
            self.page.locator("table").first.wait_for(state="visible", timeout=10000)
            self.wait_for_loading_clear(timeout=10.0)

    def get_registered_vaccines(self) -> List[str]:
        """현재 등록된 지정 백신 이름 목록 반환 (미등록 시 빈 리스트)"""
        self.goto_virus_vaccine()
        self.wait_for_loading_clear(timeout=10.0)
        deadline = time.time() + 8.0
        while time.time() < deadline:
            state = self.page.evaluate(
                """() => {
                    const body = document.body.innerText || '';
                    const m = body.match(/Total\\s+(\\d+)/);
                    const total = m ? Number(m[1]) : null;
                    const rows = Array.from(document.querySelectorAll('table tbody tr'));
                    const names = [];
                    let hasEmptyRow = false;
                    for (const tr of rows) {
                        const txt = (tr.innerText || '').trim();
                        if (txt.includes('데이터가 없습니다')) {
                            hasEmptyRow = true;
                            continue;
                        }
                        const tds = Array.from(tr.querySelectorAll('td'));
                        if (tds.length < 3) continue;
                        const name = (tds[2].innerText || '').trim();
                        if (name) names.push(name);
                    }
                    return { total, names, hasEmptyRow };
                }"""
            )
            total = state.get("total")
            names = state.get("names") or []
            if total == 0 and state.get("hasEmptyRow"):
                return []
            if total is not None and total > 0 and len(names) >= total:
                return list(names)
            self.page.wait_for_timeout(200)
        return list(state.get("names") or [])

    def _dismiss_confirm_modals(
        self,
        max_clicks: int = 4,
        first_timeout: float = 5.0,
        next_timeout: float = 2.5,
    ) -> int:
        """등록/삭제 직후 표시되는 확인/알림 모달을 모두 닫고 로딩 종료까지 대기"""
        clicked_count = 0
        for idx in range(max_clicks):
            wait_sec = first_timeout if idx == 0 else next_timeout
            labels = ("확인", "예", "삭제") if idx == 0 else ("확인", "예", "삭제", "닫기")
            res = self._click_any_modal_button(labels, timeout=wait_sec, loading_timeout=12.0)
            if res is None:
                break
            btn_label, modal_text = res
            clicked_count += 1
            summary = modal_text.replace("\n", " | ")[:80]
            print(f">>> [관리자 웹] 모달 처리 ({clicked_count}): '{btn_label}' 클릭 ({summary})")
        self.wait_for_loading_clear(timeout=12.0)
        return clicked_count

    def add_vaccine(self, name: str, timeout: float = 10.0) -> None:
        """지정 백신 1건 등록 (이미 등록되어 있으면 스킵)"""
        target = name.strip()
        if not target:
            raise ValueError("등록할 백신 이름이 비어 있습니다.")

        current = self.get_registered_vaccines()
        if target in current:
            print(f">>> [관리자 웹] 백신 '{target}' 이미 등록됨 -> 스킵")
            return

        print(f">>> [관리자 웹] 바이러스 백신 등록: '{target}'")
        self.page.get_by_role("button", name="등록", exact=True).first.click()

        # '바이러스 백신 등록' 모달 표시 대기
        modal_heading = self.page.locator("text=바이러스 백신 등록").first
        modal_heading.wait_for(state="visible", timeout=5000)

        # 모달 내부 텍스트 입력창(검색어 입력 제외)에 백신명 입력
        name_input = self.page.locator("input[type='text']:not([placeholder='검색어 입력'])").last
        name_input.wait_for(state="visible", timeout=5000)
        name_input.fill(target)

        save_btn = self.page.locator(".customModalFooter button:has-text('저장')").first
        if save_btn.count() == 0:
            save_btn = self.page.get_by_role("button", name="저장", exact=True).last
        save_btn.wait_for(state="visible", timeout=5000)
        save_btn.click()

        # 모달이 닫히거나 확인 알림창 처리
        self._dismiss_confirm_modals(max_clicks=3, first_timeout=5.0, next_timeout=2.0)

        deadline = time.time() + timeout
        while time.time() < deadline:
            if target in self.get_registered_vaccines():
                print(f">>> [관리자 웹] 백신 '{target}' 등록 확인 완료")
                return
            self.page.wait_for_timeout(200)
        raise TimeoutError(
            f"백신 '{target}' 등록 후 목록 반영 대기 시간 초과 (현재 목록: {self.get_registered_vaccines()})"
        )

    def delete_vaccines(self, names: List[str], timeout: float = 15.0) -> None:
        """지정된 이름의 백신들을 체크박스 선택 후 '목록 삭제'로 제거"""
        targets = [n.strip() for n in names if n and n.strip()]
        if not targets:
            return

        current = self.get_registered_vaccines()
        to_delete = [n for n in targets if n in current]
        if not to_delete:
            print(f">>> [관리자 웹] 삭제 대상 {targets} 미존재 -> 스킵")
            return

        self._clear_blocking_modals()
        print(f">>> [관리자 웹] 바이러스 백신 삭제: {to_delete}")
        rows = self.page.locator("table tbody tr")
        checked_count = 0
        for i in range(rows.count()):
            row = rows.nth(i)
            tds = row.locator("td")
            if tds.count() < 3:
                continue
            row_name = tds.nth(2).inner_text().strip()
            if row_name in to_delete:
                cb = row.locator("input[type='checkbox']").first
                if not cb.is_checked():
                    cb.check()
                checked_count += 1

        if checked_count == 0:
            return

        self.page.get_by_role("button", name="목록 삭제", exact=True).first.click()
        self._dismiss_confirm_modals(max_clicks=4, first_timeout=5.0, next_timeout=2.5)

        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._has_blocking_modal():
                self._dismiss_confirm_modals(max_clicks=2, first_timeout=1.5, next_timeout=1.5)
            remaining = self.get_registered_vaccines()
            if not any(n in remaining for n in to_delete):
                print(f">>> [관리자 웹] 백신 삭제 확인 완료 (잔여 목록: {remaining})")
                return
            self.page.wait_for_timeout(200)
        raise TimeoutError(
            f"백신 {to_delete} 삭제 후 목록 반영 대기 시간 초과 "
            f"(현재 목록: {self.get_registered_vaccines()}, 오버레이: {self._describe_visible_overlays()})"
        )

    def clear_all_vaccines(self, timeout: float = 10.0) -> None:
        """등록된 모든 지정 백신 삭제 (모든 백신 점검 기본 상태로 복원)"""
        current = self.get_registered_vaccines()
        if not current:
            return
        self.delete_vaccines(current, timeout=timeout)

    def set_registered_vaccines(self, names: List[str], timeout: float = 10.0) -> List[str]:
        """
        서버의 지정 백신 목록이 정확히 `names`와 일치하도록 추가/삭제 동기화합니다.
        빈 리스트([])를 전달하면 지정 백신을 모두 해제합니다.
        """
        desired = list(dict.fromkeys(n.strip() for n in names if n and n.strip()))
        current = self.get_registered_vaccines()

        extras = [n for n in current if n not in desired]
        if extras:
            self.delete_vaccines(extras, timeout=timeout)

        missing = [n for n in desired if n not in current]
        for name in missing:
            self.add_vaccine(name, timeout=timeout)

        final_list = self.get_registered_vaccines()
        assert set(final_list) == set(desired), (
            f"서버 지정 백신 동기화 실패: 기대={desired}, 실제={final_list}"
        )
        print(f">>> [관리자 웹] 지정 백신 최종 상태: {final_list}")
        return final_list

    @contextmanager
    def preserve_vaccines(self) -> Iterator[List[str]]:
        """
        진입 시 원래 등록되어 있던 백신 목록을 저장하고,
        블록 종료 시(예외 발생 포함) 반드시 원래 목록으로 원복합니다.
        """
        original = self.get_registered_vaccines()
        print(f">>> [관리자 웹] 원래 지정 백신 백업: {original}")
        try:
            yield original
        finally:
            try:
                print(f">>> [관리자 웹] 지정 백신 원복 시작: {original}")
                self.set_registered_vaccines(original)
            except Exception as e:
                print(f">>> [경고] 지정 백신 원복 중 오류: {e}")
