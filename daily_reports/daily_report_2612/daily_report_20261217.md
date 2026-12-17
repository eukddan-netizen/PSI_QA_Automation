# 일일 업무 보고서

## 1. 기본 정보
- **일자**: 2026-12-17 (목)
- **작성자**: QA 자동화 담당
- **프로젝트**: PSI 보안점검 자동화 (`PSI_QA_Automation`)
- **대상 브랜치**: `psi_5.1` (`origin/psi_5.1` 푸시 완료)

---

## 2. 금일 업무 요약
1. **Windows 11 창 전면 활성화 보강 및 클라이언트 핸들 자동 재바인딩 구현**
   - Windows 11 전경 잠금으로 인해 대상 창이 전면으로 올라오지 않고 작업표시줄에서만 깜빡이던 현상을 해결하기 위해 `HWND_TOPMOST -> HWND_NOTOPMOST` Z-Order 토글을 추가했습니다.
   - 클라이언트 기동 직후 임시/이전 창 핸들이 재생성되며 발생하던 `Invalid handle` 오류에 대응해 최대 2회 창 핸들 재탐색 및 `pywinauto` 재연결을 수행하도록 보강했습니다.

2. **알약 제거 마법사(보안 문자·재시작 모달) 감지 보강 및 `appwiz.cpl` 폴백 추가**
   - 알약 3.0 `unins000.exe`의 frameless `#32770` 보안 문자/제거 창이 빈 제목(`""`)으로 출력되거나 자체 보호로 식별이 누락되던 문제를 해결하기 위해 제목·프로세스 경로·내부 텍스트 3중 식별 로직을 도입했습니다.
   - 10초 내 제거 창 미감지 시 `appwiz.cpl` 폴백 실행, 30초 주기 대기 상태 로그 출력, 미완료 시 명시적 `TimeoutError` 발생으로 제거 단계의 관측성과 복구력을 높였습니다.

3. **2번 백신 최신 보안 패치 점검(`check_02`) 복수 백신 설치 순서 최적화 및 종료 원복 안정화**
   - 그룹 3(복수 백신 혼합) 진입 시 알약 최신(`UP_TO_DATE`) + V3 미설치 상태라면 V3 설치 전에 알약을 선제거한 뒤 `V3 -> 알약` 순으로 설치하도록 개선하여 설치 지연과 보안 문자 대기 시점 충돌을 줄였습니다.
   - `psi_client` 재기동 시 `RuntimeError` 재시도 대상을 확대하고, 마지막 테스트(`test_04_v3_lite::test_030`) `finally`에서 `schedule_final_av_cleanup()`을 동기화 호출보다 먼저 실행해 예외 상황에서도 최종 PC 원복이 보장되도록 수정했습니다.

---

## 3. 상세 작업 내역

### [1] 창 전면 활성화 및 클라이언트 핸들 자동 재바인딩 (`fix`)
- **`core/desktop_utils.py`**:
  - `bring_window_to_front()`에 `SetWindowPos(HWND_TOPMOST)` → `SetWindowPos(HWND_NOTOPMOST)` 토글을 추가해 Windows 11 전경 잠금 환경에서도 창을 물리적 최상단으로 전환
- **`core/app_controller.py`**:
  - `connect_or_launch()` 4~5단계에서 `Application(backend="uia").connect(handle=...)` 호출 시 `Invalid handle` `RuntimeError`가 발생하면 창 핸들을 재탐색(필요 시 트레이 아이콘 더블클릭 포함)하여 최대 2회 자동 재바인딩하도록 보강

### [2] 알약 제거 마법사 감지 보강 및 `appwiz.cpl` 폴백·타임아웃 처리 (`fix`)
- **`tests/security_checks/check_01_바이러스백신/antivirus_controller.py`**:
  - `_parse_uninstall_cmd()`에서 분해된 실행 경로·인자의 양끝 따옴표(`"`) 정리 보강
  - `_launch_uninstall_via_appwiz()`에서 프로그램 목록 로딩 대기(최대 12초 폴링) 추가
  - `_get_process_image_path()` 및 `_is_alyac_uninstaller_window()` 추가: 창 제목, 프로세스 경로(`unins*` + `alyac`/`estsoft`/`temp`), `#32770` 내부 텍스트(`알약 제거하기`/`알약제거`) 3중 판별로 frameless 보안 문자·제거 창 식별 보강
  - `uninstall_alyac()` 개선: 보안 문자 감지 시 전면 활성화 및 안내, 10초 내 제거 창 미감지 시 `appwiz.cpl` 폴백 제거 시도, 30초 주기 진행 로그 출력, `completed` 미충족 시 `TimeoutError` 명시적 발생
  - `dismiss_v3_popups_and_browser()`의 알약 재시작 확인 모달 판별 조건 보강(`"재시작"` 문구 또는 제거 완료 상태 기준)

### [3] 2번 백신 최신 보안 패치 점검(`check_02`) 설치 순서 최적화 및 안정화 (`fix`)
- **`tests/security_checks/check_02_백신보안패치/conftest.py`**:
  - `psi_client` 픽스처의 `relaunch()` 예외 재시도 대상을 `TimeoutError`에서 `(TimeoutError, RuntimeError)`로 확대
- **`tests/security_checks/check_02_백신보안패치/test_03_multi_antivirus.py`**:
  - `test_010_복수백신_혼합상태_AND로직_및_서버정책_검증` 시작 시 알약 최신(`UP_TO_DATE`) + V3 미설치 상태를 감지하면 알약 선제거 → V3 설치 → 알약 설치(구버전 확보) 순으로 진행하도록 최적화
- **`tests/security_checks/check_02_백신보안패치/test_04_v3_lite.py`**:
  - `test_030_서버_알약_단일지정_V3만설치_점검불가`의 `finally` 블록에서 `schedule_final_av_cleanup()`을 `set_server_vaccines_and_sync()`보다 먼저 호출하도록 순서 조정

---

## 4. 테스트 실행 검증 결과
- **알약 구버전 취약 및 상세보기 전용 검증 (`SEC-02-02-010`, `test_02_alyac.py::test_010`)**: **`PASS`** (1분 30초)
  - 알약 미설치 상태에서 신규 설치(`ALYac30 (1).exe`) → 알매니저 설치 완료 및 `'제품 실행'` → SecurityCenter2 `ON` / `OUT_OF_DATE` 상태 확인 → `ensure_alyac_outdated()` 재설치 스킵 후 취약 및 `'상세보기'` 전용 동작 정상 통과

---

## 5. 커밋 및 푸시 히스토리 (2026-12-17, `psi_5.1` → `origin/psi_5.1`)

1. `c22e6de` fix(core): 창 전면 활성화(TOPMOST 토글) 보강 및 Invalid handle 자동 재바인딩 추가
2. `dc95f7e` fix(antivirus): 알약 제거 마법사(보안 문자·재시작 모달) 감지 보강 및 appwiz.cpl 폴백·타임아웃 처리 추가
3. `ef16355` fix(check02): 복수 백신 설치 순서 최적화(알약 선제거) 및 재연결 예외·최종 원복 예약 보강

---

## 6. 향후 계획
- `check_02` 전체 스위트(그룹 1~4: Defender 단독, 알약 단독, 복수 백신, V3 단독) 연속 회귀 검증 및 최종 타사 백신 자동 원복 확인
- 후속 보안점검 항목(`check_03` 이후) 자동화 테스트 구현 및 안정화 지속
