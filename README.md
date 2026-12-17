# TrueUp

켜져 있지만 속은 고장 난 서비스를 찾는 감시 도구.

TruthLens의 사진 판별은 외부 AI를 못 쓰게 된 뒤에도 "성공"이라고 답하면서 임시 계산값을 보여줬다.
접속만 확인해서는 이런 고장을 알 수 없어서, 기능을 직접 써 보고 결과가 맞는지 보는 도구를 만들고 있다.

아직 만드는 중이다. 지금은 검사 엔진까지 됐고, 배포와 공개 화면, 고장 실험은 다음 순서다.

## 하는 일

GitHub Actions가 1시간마다 서버를 깨우면, 서버가 시간이 된 검사를 실행하고 결과를 저장한다.
2번 연속 이상하면(하루 1번짜리 검사는 1번) 디스코드로 알린다.

| 검사 | 보는 것 |
|---|---|
| http | 상태 코드, 응답 시간, 화면에 있어야 할 글자. 자던 서버가 깨는 시간은 따로 잰다 |
| json_rule | API 응답의 값이 기준과 맞는지 |
| deploy_lag | 최신 커밋이 실제로 배포됐는지 |

검사 대상은 모두 내가 배포한 사이트이고 `backend/seed/services.json`에 있다.

## 로컬에서 실행하기

Python 3.13과 Docker가 필요하다.

```bash
cp .env.example .env
docker compose up -d --wait
cd backend
python3.13 -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
alembic upgrade head
python -m trueup.seed
python -m trueup
```

테스트는 `pytest`로 돌린다. 실제 사이트를 부르지 않는다.

## 비슷한 도구

Checkly, UptimeRobot, Upptime 같은 도구가 이미 있다. 실제 업무라면 먼저 검토할 것들이다.
이 프로젝트는 겉으로 안 보이는 고장을 어디까지 자동으로 잡을 수 있는지 직접 만들어 재 보려고 시작했다.

## 문서

- [설계안](docs/design.md)
- [설계 결정](docs/ADR.md)
