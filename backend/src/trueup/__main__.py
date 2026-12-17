import os

import uvicorn

from trueup.api.app import create_app
from trueup.logging import configure_logging

if __name__ == "__main__":
    configure_logging()
    # 워커가 프로세스 안에 있으므로 프로세스는 하나만 띄운다
    uvicorn.run(
        create_app(),
        host="0.0.0.0",  # noqa: S104 - 컨테이너 밖에서 접속해야 한다
        port=int(os.environ.get("PORT", "8000")),
        log_config=None,
        access_log=False,
    )
