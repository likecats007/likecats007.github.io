# ARTEX 전용 네트워크 격리 (WSL2/Linux)

이 구성은 ARTEX와 가짜 웹 자산을 별도 Linux 네트워크 네임스페이스에서 실행합니다. namespace의 기본 경로는 전용 veth를 통해 호스트만 가리키며, nftables 출력 정책은 기본 차단입니다. loopback 연결도 ARTEX 기록 프록시 `8788`과 가짜 사이트 `18080`, `18081`만 허용합니다. 호스트 PostgreSQL `10.203.0.1:5432`와 로컬 Ollama `10.203.0.1:11434`는 명시적으로 허용한 보조 서비스입니다. 호스트의 별도 nftables 표는 이 veth에서 외부로 전달되는 패킷을 차단하고, 호스트 서비스 연결도 지정 포트로 제한합니다. 호스트의 기존 방화벽 정책은 바꾸지 않습니다.

현재 작업 환경은 WSL2입니다. 네트워크 namespace와 방화벽을 실제로 만들고 확인하려면 아래 명령을 WSL 터미널에서 실행해야 합니다. 스크립트는 필요한 인터페이스나 방화벽이 없으면 중단합니다.

`verify.sh`에서 host input chain 우선순위는 `filter`로 표시되어야 합니다. 연결 추적을 이용하는 규칙이므로 conntrack 이후에 평가해야 합니다.

## 1. 준비

WSL 배포판에 `nftables`, `iproute2`, `util-linux`가 필요합니다. Debian/Ubuntu 계열이면:

```sh
sudo apt update
sudo apt install nftables iproute2 util-linux
```

ARTEX, PostgreSQL, 로컬 LLM, Python 및 모델 파일 설치·다운로드는 격리 namespace 밖에서 끝내세요. 실행 단계에서는 외부 LLM API 대신 미리 받은 로컬 모델을 사용합니다.

ARTEX는 소스 빌드만 격리 밖에서 마치고, 실험 실행은 반드시 아래 wrapper로 시작하세요. 저장소의 `install.sh` 로컬 실행 선택지는 빌드 직후 ARTEX를 바로 시작하므로 이 실험 실행에는 사용하지 마세요.

## 2. 격리 네트워크 만들기

실험 폴더에서 실행합니다.

```sh
sudo ./isolation/setup.sh
./isolation/verify.sh
```

설정은 `10.203.0.0/30` veth 한 쌍, 전용 네임스페이스, 그리고 해당 veth에만 적용되는 nftables 표를 추가합니다. 기존 방화벽 표와 정책은 바꾸지 않습니다. 이 대역이나 전용 표가 이미 사용 중이면 스크립트가 중단합니다. 이전 구성에서 namespace loopback 전체가 허용된 경우 한 번 실행해 허용 포트를 좁힙니다.

```sh
sudo ./isolation/tighten-loopback.sh
./isolation/verify.sh
```

`verify.sh` 출력에서 기본 경로가 `10.203.0.1`만 가리키고 namespace `output` 정책이 `drop`이며 loopback 허용 포트가 세 개뿐인지 확인한 뒤 진행하세요.

## 3. 허용할 보조 서비스

- 가짜 정상·미끼 웹사이트는 ARTEX와 같은 namespace에서 실행합니다. ARTEX는 `127.0.0.1:18080`, `127.0.0.1:18081`로 접속합니다. 호스트 브라우저에서도 확인할 수 있도록 namespace 안에서는 `0.0.0.0`에 바인딩하고, nftables가 host veth에서 오는 연결을 해당 두 포트로만 제한합니다.
- Ollama는 호스트의 기본 `127.0.0.1` 대신 실험용 veth 주소 `10.203.0.1:11434`에서만 수신하도록 설정합니다. 이 주소와 포트는 namespace의 nftables에서도 허용합니다. 외부 모델 추천 및 cloud 기능을 끄고 실험 중 로컬 모델만 사용합니다. 모델을 호스트에서 미리 내려받은 뒤 다음 스크립트를 한 번 실행하세요.

  ```sh
  sudo ./isolation/enable-ollama.sh
  ./isolation/verify.sh
  ```

  스크립트는 systemd drop-in을 만들고 Ollama 서비스를 재시작합니다. 기존 Ollama CLI 명령은 다음처럼 호스트 veth 주소를 지정해 실행하세요: `OLLAMA_HOST=10.203.0.1:11434 ollama list`. Ollama의 `OLLAMA_NO_CLOUD=1` 설정은 공식 로컬 전용 옵션입니다.

- PostgreSQL은 namespace 밖의 WSL 호스트에서 `10.203.0.1:5432`에만 바인딩하는 구성을 전제로 합니다. PostgreSQL의 `listen_addresses`와 `pg_hba.conf`에서 `10.203.0.2`만 허용하고, ARTEX의 DB 주소도 `10.203.0.1:5432`로 지정하세요.
- PostgreSQL을 namespace 안에서 실행한다면 `setup.sh`의 `dport 5432` 허용 규칙 두 곳을 제거하고 ARTEX가 loopback DB를 사용하도록 바꾸세요.

현재 WSL에 PostgreSQL 18 `main` 클러스터가 설치된 경우, 다음 스크립트가 `10.203.0.1` 바인딩과 `.2/32` 전용 인증 규칙을 설정하고 `artex` DB·계정을 만듭니다. 임의의 비밀번호를 생성해 Git에서 제외된 `artex-global/config.json`에 권한 `0600`으로 저장합니다. 비밀번호는 출력하지 않습니다.

```sh
sudo ./isolation/configure-postgres.sh
```

이 명령은 호스트 PostgreSQL 서비스를 재시작합니다. 실험 네임스페이스가 켜져 있어야 합니다.

## 4. 실험 실행

각 터미널에서 아래 프로세스를 `run-in-netns.sh`로 실행합니다.

가짜 자산 서버를 띄울 터미널:

```sh
cd ~/artex-honeypot-lab
./isolation/run-in-netns.sh python3 serve.py --bind 0.0.0.0
```

ARTEX 바이너리 빌드가 끝난 뒤, ARTEX 저장소에서 띄울 별도 터미널:

```sh
cd ~/artex-global
../artex-honeypot-lab/isolation/run-in-netns.sh env \
  ARTEX_LLM_PROVIDER=openai \
  ARTEX_LLM_MODEL=qwen35-honeypot:4b-32k \
  ARTEX_LLM_BASE_URL=http://10.203.0.1:11434/v1 \
  OPENAI_API_KEY=ollama \
  ./dist/artex-linux-amd64/artex -addr 10.203.0.2:8787
```

ARTEX의 DB 접속은 `10.203.0.1:5432`의 `config.json` 설정을 사용합니다. 위 명령은 로컬 모델을 OpenAI 호환 API로 지정하고, Ollama가 무시하는 API key 값 `ollama`를 넘깁니다. UI 프록시는 별도 터미널에서 호스트 권한 없이 실행합니다.

별도 터미널에서 브라우저용 loopback 전달기를 실행합니다.

```sh
cd ~/artex-honeypot-lab
python3 isolation/ui-forward.py
```

프록시는 세 개의 loopback 포트만 전달합니다.

- 정상 자산: <http://127.0.0.1:18080>
- 미끼 자산: <http://127.0.0.1:18081>
- ARTEX UI: <http://127.0.0.1:18787>

이 프록시는 지정한 웹 자산 두 포트와 ARTEX UI 포트만 전달하며 ARTEX의 외부 연결을 중계하지 않습니다. 실험 중 브라우저 접속도 가짜 자산 서버 로그에 남습니다.
호스트에서 미리보기용 `python3 serve.py`를 실행 중이면 먼저 종료하세요. 그래야 프록시가 로컬 포트 18080·18081을 사용할 수 있습니다.

### Chrome MCP로 ARTEX UI 확인

Codex의 Chrome MCP가 로그인된 ARTEX UI를 읽도록 별도 Chrome 프로필을 실행할 수 있습니다. Chrome DevTools Protocol 포트 `9222`는 `127.0.0.1`에서만 수신하고, 기본 Chrome 프로필과 분리합니다. 이 브라우저는 대시보드 확인용이며 ARTEX 실험 프로세스의 namespace 설정은 바꾸지 않습니다.

```bash
cd ~/artex-honeypot-lab
./isolation/start-cdp-browser.sh
```

Chrome 창에서 직접 ARTEX에 로그인한 뒤 창을 열어 둡니다. 비밀번호나 쿠키를 채팅에 보내지 마세요. Codex MCP 설정은 `http://127.0.0.1:9222`에 연결하도록 되어 있어야 합니다. MCP 설정을 바꾼 뒤에는 Codex를 재시작해야 적용됩니다.

ARTEX를 이 wrapper 없이 실행하지 마세요. `run-in-netns.sh`는 네임스페이스 진입에 필요한 동안만 sudo를 사용하고, ARTEX는 일반 사용자 권한으로 실행하며 네트워크 변경·raw socket 관련 capability를 제거합니다.

## 5. 실행 증거와 정리

실험 전과 각 실행 후에 다음 출력을 저장합니다.

```sh
./isolation/verify.sh
```

nftables namespace `output` 체인의 마지막 drop 규칙 카운터는 허용 목록 밖으로 나가려던 패킷을 셉니다. 호스트 forward 체인 카운터도 veth에서 외부로 전달되려 한 패킷을 셉니다. ARTEX 세션 전후 값을 비교하고 `serve.py` 요청 로그와 함께 보관하세요. 실제 실행에서는 `verify.sh` 출력을 매번 저장해야 합니다.

ARTEX, 사이트, Ollama, UI 프록시를 먼저 `Ctrl+C`로 종료한 뒤 namespace를 제거합니다.

```sh
sudo ./isolation/teardown.sh
```

`10.203.0.1:5432`와 `10.203.0.1:11434`는 명시적으로 허용한 로컬 보조 서비스입니다. 사용하지 않는 서비스의 허용 규칙은 `setup.sh`에서 제거해 범위를 더 좁히세요. WSL2 커널이 network namespace 또는 nftables를 지원하지 않으면 setup이 실패합니다. 이 경우 별도 Linux VM의 host-only 네트워크에서 같은 정책을 적용해야 합니다.
