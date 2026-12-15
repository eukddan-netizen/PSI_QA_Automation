# 일일 업무 보고서

## 1. 기본 정보
- **일자**: 2026-12-10 (목)
- **작성자**: QA 자동화 담당
- **프로젝트**: PSI 보안점검 자동화 (`PSI_QA_Automation`)
- **대상 브랜치**: `psi_5.1` (`origin/psi_5.1` 푸시 완료)

---

## 2. 금일 업무 요약
1. **1번 보안점검 항목(바이러스 백신 설치 및 실행 여부) 전체 자동화 구현 및 전 항목 통과**
   - Windows Defender, 알약, AhnLab V3 Lite 등 실제 상용 백신의 설치·제거와 실시간 감시 ON/OFF, 관리자 웹의 지정 백신 정책(미설치 차단, 단일 지정, 복수 지정 OR 조건, 점수 연동)까지 총 **5개 그룹(13개 테스트 케이스 / 30개 TC)**을 자동화했습니다.
   - 실제 PC 환경에서 13개 테스트 케이스 전체 실행 결과 **13/13 전원 통과(PASS, 총 25.8분)**를 확인했습니다.

2. **실환경 백신 설치·제거 과정의 화면 간섭 및 안정성 문제 해결**
   - V3 설치·제거 중 뜨는 광고·안내 팝업과 웹사이트 탭을 정리할 때, 사용자 테스트 웹 콘솔이 열린 브라우저 창 전체를 닫던 문제를 **해당 탭 1개만 닫도록** 수정해 웹 콘솔을 보호했습니다.
   - 알약 설치/제어 후 메인 창이 화면을 가린 채 남아 있던 문제와, 알약 제거 시 보안 문자(CAPTCHA) 창이 뒤에 숨어 보이지 않던 문제를 수정해 자동으로 창을 정리하고 제거 창을 맨 앞으로 띄우도록 개선했습니다.
   - 제거 완료 후 뜨는 재시작 확인 팝업은 자동으로 `취소`를 눌러 테스트 중 PC가 재부팅되지 않도록 방지했습니다.

3. **장시간 실행 시 관리자 웹 세션 만료 및 로딩 타이밍 오류 해결**
   - 20분 이상 연속 테스트 중 관리자 웹 세션이 만료되어 로그인 화면으로 비동기 전환될 때 타임아웃으로 실패하던 문제를, 폴링 방식으로 자동 감지·재로그인 후 원래 페이지로 재이동하도록 수정했습니다.
   - 지정 백신 목록 페이지(`/pcsafeVirusVaccine`) 초기 로딩 중 목록이 잠시 0건으로 읽히던 타이밍 오류도 함께 해결했습니다.

4. **테스트 웹 콘솔(대시보드) 사용성 및 로그 가독성 개선**
   - 1번 백신 점검의 5개 세부 그룹을 대시보드에서 개별 선택해 실행할 수 있도록 계층형 타깃 선택기 및 테스트 트리 UI를 개선했습니다.
   - 테스트 로그에서 공통 절차 로그(로그인, 트레이 탐색, 화면 전환 등)와 테스트별 핵심 검증 로그(점검 결과, 점수, 진단결과 확인)를 **색상으로 구분**하고, **`핵심만 보기` 탭**으로 한눈에 통과 근거를 확인할 수 있게 개선했습니다.

---

## 3. 상세 작업 내역

### [1] 1번 바이러스 백신 점검 자동화 전체 구현 (`feat`)
- **관리자 웹 백신 관리 페이지 객체 추가** (`pages/server/pcsafe_virus_vaccine_page.py`):
  - `/pcsafeVirusVaccine` 지정 백신 목록 조회, 등록, 선택 삭제, 전체 초기화, 원복(`preserve_vaccines`) 기능 구현
- **백신 제어 및 OS/Windows 보안 검증 모듈 구현** (`tests/security_checks/check_01_바이러스백신/antivirus_controller.py`, `os_handler.py`, `conftest.py`):
  - Windows `SecurityCenter2` 기반 백신 상태 조회, Defender/V3 Lite/알약 설치·제거 및 실시간 감시 ON/OFF 자동화
  - `조치` 클릭 후 열리는 `Windows 보안` 화면 상태 검증기 및 클라이언트 정책 동기화(`relaunch`) 공통 픽스처 구성
  - 사전 OS 백신 상태(`SecurityCenter2`) 및 상세보기 진단결과 키워드 검증 로그 추가
- **5개 세부 그룹 테스트 구현 (총 13개 케이스 / 30개 TC, `28_0001`~`28_0030`)**:
  - 그룹 1 (`test_01_defender.py`): Windows Defender 단독 ON/OFF, 조치, 재점검
  - 그룹 2 (`test_02_server_policy.py`): 서버 미존재 백신(`test`) 등록·차단·해제 및 1·2번 항목 점수 연동(-30점) 검증
  - 그룹 3 (`test_03_alyac.py`): 알약 단독 ON/OFF, Defender 자동/수동 OFF 분기①·②, 서버 단일 지정 정책 우회 방지
  - 그룹 4 (`test_04_multi_antivirus.py`): V3+알약 복수 백신 4가지 상태 조합(`O,O` / `O,X` / `X,O` / `X,X`) 및 서버 복수 지정 OR 조건 검증
  - 그룹 5 (`test_05_v3_lite.py`): V3 Lite 단독 ON/OFF·조치·재점검, 서버 V3/알약 단일 지정 대칭 차단 검증 (`28_0030` TC 문서 반영 포함)

### [2] 실환경 백신 UI/팝업 및 브라우저 보호 안정화 (`fix`)
- **`tests/security_checks/check_01_바이러스백신/antivirus_controller.py`**:
  - `_close_browser_tab_by_keyword()` 추가: V3 `V3 365 클리닉` 페이지 정리 시 `win.close()` 대신 개별 탭 닫기(X) 또는 `Ctrl+W`로 단일 탭만 닫아 `PSI QA Monitor` 등 사용자 웹 콘솔 보호
  - `close_alyac_main_window()` 추가: 알약 설치·조작·제거 전후로 `ALYac` 메인 창을 안전하게 닫고 트레이 에이전트(`AYAgent`)는 유지
  - `uninstall_alyac()` 개선: `WinSta0\Default` 데스크톱 실행 + `'알약 제거하기'` 창 최상단 활성화(`bring_window_to_front`) + 보안 문자(CAPTCHA) 안내 로그 + 재시작 확인 모달 우측 `취소` 자동 클릭
  - V3 알림 팝업(`APP_CHECKBOX2` 쇼핑 즐겨찾기 해제 후 `APP_BUTTON_CLOSE` 클릭) 및 알약 UI/WSC 상태 불일치 시 역토글 방지 로직 보강

### [3] 관리자 웹 SPA 세션 만료 자동 복구 및 로딩 안정화 (`fix`)
- **`pages/server/base_page.py`**:
  - `ensure_authenticated_page()` 공통 헬퍼 추가: SPA 비동기 리다이렉트로 뒤늦게 뜨는 로그인 화면(`input[type='password']`) 및 세션 만료 알림 모달을 폴링 감지해 자동 재로그인 후 목표 URL로 재이동
- **`pages/server/pcsafe_virus_vaccine_page.py`**, **`pages/server/pcsafe_manage_page.py`**:
  - `goto_virus_vaccine()`, `goto_pcsafe_manage()`에 공통 SPA 인증·이동 헬퍼 적용 및 초기 로딩 `Total 0` 오탐 레이스 컨디션 수정

### [4] 대시보드 서브그룹 실행 및 로그 가독성 UI 개선 (`feat`)
- **`tests/security_checks/catalog.yaml`**, **`dashboard/*`**, **`frontend/src/components/TargetSelector.tsx`**, **`TestTreePanel.tsx`**:
  - 1번 백신 점검 5개 서브그룹 카탈로그 연동 및 계층형 타깃 선택·테스트 트리 UI 개선 (`.\run 1 [그룹]` CLI 실행도 동시 지원)
- **`frontend/src/components/ExecutionStream.tsx`**:
  - 로그 자동 분류(`classifyLogCategory`) 기반 색상 구분 적용 (초록: 핵심 검증 / 파랑: 주요 동작 / 흐린 회색: 공통 절차 / 노랑: 경고 / 빨강: 오류)
  - 로그 콘솔 상단에 `전체` / `핵심만 보기` 탭 및 색상 범례 추가 후 프론트엔드 번들(`dashboard/static`) 빌드 반영

---

## 4. 테스트 실행 검증 결과
- **실행 대상**: `1. 바이러스 백신 설치 및 실행 여부 점검` 전체 (5개 그룹, 13개 테스트 케이스)
- **실행 결과**: **13 / 13 PASS (성공률 100%)**, 총 소요 시간 **25.8분** (`run_20261210_164847_f07199`)

---

## 5. 한계점 및 제약 사항
1. **Windows UAC(사용자 계정 컨트롤) 제어 불가**
   - 백신 설치·제거 및 Windows Defender 실시간 감시 제어는 관리자 권한이 필수이나, Windows UAC 승인 팝업(보안 데스크톱)은 OS 보안 정책상 자동화 프로그램이 직접 클릭하거나 우회할 수 없습니다.
   - 이에 따라 테스트 실행 주체(대시보드 서버 또는 터미널)를 반드시 **관리자 권한**으로 실행해야 하며, UAC 알림이 켜진 환경에서는 설치·제거 시 수동 승인이 필요할 수 있습니다.

2. **상용 백신(V3 Lite / 알약) 제거 시 보안 문자(CAPTCHA) 수동 입력 필요**
   - V3 Lite와 알약은 악성코드에 의한 강제 삭제를 막기 위한 자체 보호 기능으로, 프로그램 제거 단계에서 **보안 문자(CAPTCHA) 입력**을 요구합니다.
   - 자동화로 보안 문자를 우회할 수 없기 때문에, 제거 창이 뜨면 자동화가 해당 창을 화면 맨 앞으로 띄우고 `[사용자 입력 필요]` 안내를 출력한 뒤 **담당자가 보안 문자를 직접 입력·확인할 때까지 대기**하는 반자동 방식으로 동작합니다. (완전 무인 야간 배치 실행에는 제약 존재)

---

## 6. 커밋 및 푸시 히스토리 (2026-12-10, `psi_5.1` → `origin/psi_5.1`)

1. `c4eb675` feat(server): /pcsafeVirusVaccine 바이러스 백신 관리 Page Object 추가
2. `048f4ef` feat(check01): Defender·V3 Lite·알약 제어 및 Windows 보안 UIA 검증기 구현
3. `28a68db` feat(check01): 1번 백신 점검 OS 핸들러(set_vulnerable/set_secure/is_secure) 구현
4. `bf84246` feat(check01): 가시 Chrome 관리자 세션 및 클라이언트 정책 동기화 공통 conftest 구현
5. `dab196e` feat(check01): 그룹 1 Windows Defender 단독 테스트(28_0001~28_0004) 구현
6. `3e04608` feat(check01): 그룹 2 서버 미설치 백신 정책 및 점수 연동 테스트(28_0027~28_0029) 구현
7. `df4b568` feat(check01): 그룹 3 알약 단독·Defender 분기①/②·정책 우회 방지 테스트 구현
8. `93e676e` feat(check01): 그룹 4 복수 백신(V3+알약) 조합 및 복수 지정 OR 조건 테스트 구현
9. `6be16c9` feat(check01): 그룹 5 V3 Lite 단독·단일 지정 테스트 구현 및 기존 스켈레톤 정리
10. `01150f1` chore(run): 1번 백신 점검 5개 세부 그룹 마커 등록 및 .\run 1 [그룹] 실행 지원
11. `bfda873` fix(check01): 알약 제거하기 보안 문자(CAPTCHA) 화면 감지 및 사용자 입력 대기 처리
12. `3dbfc69` feat(check01): V3 단독 그룹에 서버 '알약' 단일 지정 시 V3 차단 대칭 테스트 추가
13. `c69a703` docs(tc): PSI_TC_antivirus_v2.xlsx에 28_0030(알약 단일 지정 시 V3 차단) TC 추가 및 집계 수식 확장
14. `9499007` fix(check01): 알약 제거 재시작 팝업 자동 취소, V3/알약 조작 후 창 자동 종료 및 V3 설치 타임아웃 360초 보강
15. `cb5f290` fix(check01): 알약 UI=ON/WSC=OFF 불일치 시 역토글 방지 및 잔여 중지 확인 모달 자동 정리
16. `362b171` fix(check01): 장시간 실행 시 관리자 웹 세션 만료 자동 재로그인 및 알약 공존 시 V3 설치 지연 방지
17. `fde04ec` fix(server): /pcsafeVirusVaccine 초기 로딩 중 Total 0 오탐 레이스 컨디션 수정
18. `69d9231` fix(check01): V3 알림 팝업(APP_CHECKBOX2 해제 + APP_BUTTON_CLOSE 클릭) 및 알약 재시작 모달 우측 취소 확실히 처리
19. `fd81326` feat(dashboard): check01 서브그룹 카탈로그 연동 및 계층형 타깃 선택/테스트 트리 UI 개선
20. `a3642d6` feat(check01): 사전 OS 백신 상태(SecurityCenter2) 및 상세보기 진단결과 키워드 검증 로그 추가
21. `bc46f8c` fix(check01): V3 정리 시 단일 탭만 닫아 웹 콘솔 보호, 알약 메인 창 자동 정리 및 제거 창 전면화·CAPTCHA 안내 통합
22. `b0debf5` fix(server): 관리자 웹 SPA 비동기 세션 만료/리다이렉트 폴링 감지 및 자동 재로그인 복구 보강
23. `704abc4` feat(frontend): 로그 색상 구분(핵심/주요 동작/공통) 및 핵심만 보기 탭 추가

---

## 7. 향후 계획
- 개선된 로그 색상 구분 및 `핵심만 보기` 필터 기반으로 다른 보안점검 항목(`check_02` 이후) 순차 자동화 확대
- `psi_5.1` 브랜치 안정성 확인 후 후속 보안점검 항목 카탈로그 및 대시보드 연동 지속 진행
