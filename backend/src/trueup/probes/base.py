from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from trueup.probes.safe_http import SafeHttpClient


@dataclass(frozen=True)
class ProbeDeps:
    http: SafeHttpClient
    sleep: Callable[[float], None]
    now: Callable[[], datetime]
    github_token: str | None = None


class ProbeConfig(BaseModel):
    # 오타 난 설정이 조용히 무시되면 검사하는 줄 알고 안 하게 된다
    model_config = ConfigDict(extra="forbid", frozen=True)
