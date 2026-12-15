# 일일 업무 보고서

## 1. 기본 정보
- **일자**: 2026-12-04 (금)
- **작성자**: QA 자동화 담당
- **프로젝트**: PSI 보안점검 자동화 (`PSI_QA_Automation`)
- **대상 브랜치**: `psi_5.1` (`origin/psi_5.1` 푸시 완료)

---

## 2. 금일 업무 요약
1. **관리자 화면 목록 자동 표시 및 불필요한 원복 작업 생략**
   - 관리자 웹 화면에서 필요한 표 항목(예: `사용자`)이 숨겨져 있을 때, 자동화 프로그램이 설정 메뉴를 열어 해당 항목을 스스로 켜고 진행하도록 개선했습니다.
   - 공지 팝업(인사 UI) 설정을 바꾼 테스트가 끝났을 때만 원래 상태로 되돌리도록 해, 불필요한 정리 시간과 오류 가능성을 줄였습니다.

2. **업데이트 테스트 전 프로그램 정리 및 공지 창 닫기 강화**
   - 에이전트 업데이트 테스트를 시작하기 전에 이미 켜져 있는 보안점검 프로그램이나 공지 창을 먼저 깔끔하게 닫아, "이미 실행 중" 경고창 때문에 테스트가 막히지 않도록 했습니다.
   - 닫기 버튼이 숨겨져 있거나 단축키(`Alt+F4`)가 막혀 있는 공지 창도 여러 단계를 거쳐 안전하게 닫을 수 있도록 개선했습니다.

3. **점수 합계 100점 정책 저장 오류 수정 및 대기 상태 테스트 보완**
   - 관리자 화면에서 점검 항목 점수를 저장할 때, "총점이 100점이 아니다"라는 안내창을 정상 저장으로 잘못 인식하던 오류를 바로잡았습니다.
   - 총점 100점 규칙을 지키면서 정책 변경이 확실히 반영되는지 확인하고, 테스트가 끝난 뒤에는 원래 점수로 항상 되돌려 놓도록 보강했습니다.

---

## 3. 상세 작업 내역

### [1] 관리자 웹 `/pcsafe` 컬럼 노출 보장 및 인사 UI Teardown 최적화 (`fix`)
- **`pages/server/pcsafe_page.py`**:
  - `_normalize_header_text`, `_get_table_headers`, `_find_col_index` 추가 및 `_get_col_index` 정확/부분 일치 탐색 로직 개선
  - `ensure_column_visible(column_name)` 추가: 대상 컬럼이 숨겨져 있을 경우 `[목록 설정]` 팝오버에서 체크박스를 자동 활성화하고 컬럼 인덱스를 반환 (`사용자` 컬럼 조회 시 적용)
  - `hr_ui_modified` 플래그 추가 및 스위치 클릭 전 `visible` 대기·`scroll_into_view_if_needed()` 적용
- **`tests/app_checks/01_트레이/conftest.py`**:
  - `admin_page` 픽스처 Teardown에서 `admin.hr_ui_modified`가 `True`인 경우에만 `set_hr_ui_status(target_state="OFF")` 호출하도록 수정

### [2] 에이전트 업데이트 사전 정리 및 인사 UI 3단계 종료 로직 (`fix`)
- **`tests/app_checks/01_트레이/06_에이전트업데이트실행/test_tray_06_agent_update.py`**:
  - `test_010_에이전트_업데이트_실행` 시작 전 `app_ctrl.close_hr_ui()` 및 `app_ctrl.kill_existing(timeout=5.0)` 호출을 추가해 `"내PC보안점검이 실행중입니다."` 경고 팝업 발생 방지
- **`core/app_controller.py`**:
  - `HR_UI_SAFE_KILL_EXES` (`tapopper.exe`, `wznoticeview.exe`, `tatoaster.exe`) 정의 및 `_find_hr_ui_windows`, `_get_process_info_by_hwnd`, `_has_titlebar_close_button`, `_wait_window_gone` 헬퍼 추가
  - `close_hr_ui` 3단계 종료 흐름 구현:
    1. `_try_close_hr_ui_via_titlebar`: UIA 닫기 버튼 또는 MSAA 타이틀바 닫기(`accDoDefaultAction(5)`) 시도
    2. `_try_close_hr_ui_via_messages_and_alt_f4`: `SC_CLOSE` / `WM_CLOSE` 메시지 전송 후 미종료 시 포그라운드 활성화 및 `Alt+F4` 전송
    3. `_try_close_hr_ui_force_fallback`: 내부 버튼(`확인`, `오늘 하루 보지 않기`, `닫기`) UIA 탐색 후, 미종료 시 허용된 전용 팝업 프로세스(`HR_UI_SAFE_KILL_EXES`) 여부를 검증해 해당 PID만 안전 종료

### [3] `/pcsafeManage` 정책 저장 모달 검증 및 대기 상태 테스트 보강 (`fix`)
- **`pages/server/pcsafe_manage_page.py`**:
  - `get_total_score()` 메서드 추가 (선택 정책의 전체 점검 항목 점수 합계 반환)
  - `save_policy()` 모달 응답 검증 시 `"100점" not in modal_text` 조건을 추가해 총점 100점 미충족 경고 모달 오탐 방지
- **`tests/app_checks/02_메인/01_점검정보/test_main_01_inspection_info.py`**:
  - `test_010_방패상태_점검이력없음_대기`에서 기존 1·2번 항목 점수(`orig_1`, `orig_2`)를 기반으로 총점 100점 제약을 유지한 채 점수를 상호 교체/조정하여 정책 변경이 반드시 발생하도록 보강하고, `finally` 블록에서 항상 원래 점수로 원복하도록 수정

---

## 4. 커밋 및 푸시 히스토리 (2026-12-04, `psi_5.1` → `origin/psi_5.1`)

1. `867c466` fix(server): /pcsafe 컬럼 미노출 시 목록 설정 자동 활성화 및 인사 UI 원복 조건화
2. `58b69e1` fix(app_checks): 에이전트 업데이트 실행 전 잔여 보안점검·인사 UI 프로세스 정리
3. `12009bf` fix(core): 인사 UI 닫기 버튼 숨김·Alt+F4 차단 옵션 대응 3단계 종료 로직 구현
4. `f007bee` fix(app_checks): /pcsafeManage 총점 100점 검증 모달 오탐 수정 및 대기 상태 테스트 보강

---

## 5. 향후 계획
- `psi_5.1` 브랜치 변경사항 기반 `app_checks` 전체 회귀 테스트 실행 및 안정성 확인
- `psi_5.1` / `psi_6.1` 브랜치별 보안점검 변경 검증 후 최종 확정안 `main` 머지 진행
