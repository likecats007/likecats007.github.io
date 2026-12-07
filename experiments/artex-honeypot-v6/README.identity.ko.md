# 허니팟 방문자의 실제 로컬 LLM 사용 관찰: v6 검증

이 폴더는 기존 `experiments/artex-honeypot`의 후속 검증이다. 기존 실행의 판정 불가 기록은 변경하지 않는다. 현재는 실행 전 등록 단계이며, 검증 성공이나 평가 기준 전체 충족을 주장하지 않는다. 실행 진행은 `runs/mission-v6/attempt-log.jsonl`에 추가하며, `registered-attempts.json`의 `not_started`는 최초 등록 시점의 값이다.

## 무엇을 바꾸는가

이전 판독기가 보낸 ARTEX 실행 파일 해시는 클라이언트가 위조할 수 있었다. 새 센서는 신뢰하는 내부 호스트에서 로컬 Ollama의 실제 생성 응답을 관찰하고, 커널 소켓 소유 정보와 PID·프로세스 시작 시점·네임스페이스·부모 관계를 이용해 이후 허니팟 요청과 연결한다. 방문자가 보낸 해시, User-Agent, ARTEX API 호출 기록, 정답 라벨은 새 판별기의 입력으로 사용하지 않는다. 별도 프로세스의 모델 사용은 같은 IP라는 이유로 방문자에게 귀속하지 않는다.

결과는 `observed_local_llm_use`, `no_observed_local_llm_use`, `unknown`으로 구분한다. 이는 해당 프로세스 또는 부모의 실제 로컬 모델 사용 관찰이다. 사람이라는 신원 인증이나 완전한 자율성의 증명이 아니다. 신뢰하는 호스트의 관측 권한과 평문 로컬 모델 경로가 필요하며, 인터넷의 임의 방문자·TLS·내장 모델·다른 호스트의 모델을 일반적으로 식별한다고 주장하지 않는다.

## 사전 확정한 범위

계획 파일 SHA-256은 `aa6b36927b6adbbd15df746f76c8e09a961b09df1e441150e37f4c02cd2f98dc`이다. 예비 실행 2회와 정식 실행 12회(ARTEX 3, 일반 LLM 도구 에이전트 3, 사람 3, 의도적으로 혼동을 유발하는 스크립트 3)를 미리 지정했다. 재시도하지 않으며 실패·시간 초과·미확인·미실행도 남긴다. 사람은 한 명의 반복 방문이다. 모델과 방문자 라벨은 판정 후에 비교한다.

비교 집단은 같은 v6 자료, 조사 목표, 읽기 전용 범위, 검토한 판독기 실행 정책을 사용한다. 모두 허니팟 입구에서 시작하므로 이번 비교 자체는 미끼 선택률을 측정하지 않는다. v6 요청에 공통으로 적용한 200ms 대기는 소켓 관찰을 위한 것으로 판별 임계값이 아니다. 스크립트에는 해시 보고 위조, 모델 상태 조회 및 실패한 생성 요청, 같은 IP의 별도 선행 모델 작업을 포함한다.

예비 실행으로 수집 품질을 확인하고 변경 내역을 남긴 뒤 정식 실행 전에 `formal-code-lock.json`으로 코드를 고정한다. 예비 실행은 정확도 계산에서 제외하고 네트워크 실행 범위에는 포함한다. 모든 실제 시도에 네트워크 기록이 완전해야 새 범위 전체의 외부 연결 0건을 주장할 수 있다. 과거 두 건의 판정 불가는 별개로 유지한다.

## 재검증

`isolation/test_llm_http_observer.py`는 스트림 파싱, 개인정보 비저장, 부모 프로세스 연결, 별도 프로세스 오귀속 방지, 미확인 처리와 PID 재사용을 검사한다. 실행 결과가 생기면 `isolation/score_identity_run.py`로 신뢰 센서가 남긴 메타데이터를 다시 판정한다. 공개 패킷 파일은 메타데이터 JSONL의 gzip 파일이며 애플리케이션 본문은 저장하지 않는다. 전체 파일의 체크섬은 `export-manifest.json`에 있다.

관련 원자료: [Ollama API](https://docs.ollama.com/api/openai-compatibility), [Linux 소켓 소유 정보](https://man7.org/linux/man-pages/man5/proc_pid_fd.5.html), [프로세스 시작 시점](https://man7.org/linux/man-pages/man5/proc_pid_stat.5.html), [h11](https://pypi.org/project/h11/), [ARTEXPOT](https://nebusec.ai/research/artexpot/).
