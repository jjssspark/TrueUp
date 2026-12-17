from typing import Any

from trueup.domain.status import Outcome, Status
from trueup.probes.base import ProbeConfig, ProbeDeps
from trueup.probes.deploy_lag import DeployLagConfig, probe_deploy_lag
from trueup.probes.http_probe import HttpConfig, probe_http
from trueup.probes.json_rule import JsonRuleConfig, probe_json_rule
from trueup.probes.safe_http import BlockedTarget, ProbeError

__all__ = ["ProbeDeps", "parse_config", "run_probe"]

_PROBES = {
    "http": (HttpConfig, probe_http),
    "json_rule": (JsonRuleConfig, probe_json_rule),
    "deploy_lag": (DeployLagConfig, probe_deploy_lag),
}


def parse_config(kind: str, config: dict[str, Any]) -> ProbeConfig:
    return _PROBES[kind][0].model_validate(config)


def run_probe(kind: str, config: dict[str, Any], deps: ProbeDeps) -> Outcome:
    probe = _PROBES[kind][1]
    try:
        return probe(parse_config(kind, config), deps)
    except BlockedTarget as error:
        return Outcome(Status.UNKNOWN, str(error))
    except ProbeError as error:
        return Outcome(Status.DOWN, str(error))
