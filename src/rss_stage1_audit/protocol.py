"""Official RSS Stage 1 rubric and timeline."""

from enum import StrEnum
from importlib.resources import files
from pathlib import Path
from typing import Any, TypedDict

import yaml

PROTOCOL_ID = "rss2027_stage1"


class ExecutionMode(StrEnum):
    LOCAL_OFFLINE = "local_offline"
    REMOTE_NO_TOOLS = "remote_no_tools"
    REPLAY = "replay"
    ACQUISITION = "acquisition"


class Protocol(TypedDict):
    rubric: dict[str, Any]
    timeline: dict[str, Any]


def _load_yaml(name: str) -> dict[str, Any]:
    directory = files("rss_stage1_audit").joinpath(PROTOCOL_ID)
    if not directory.is_dir():  # The editable tree keeps the YAML outside src/.
        directory = Path(__file__).resolve().parents[2] / "protocols" / PROTOCOL_ID
    data = yaml.safe_load(directory.joinpath(name).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("protocol_id") != PROTOCOL_ID:
        raise ValueError(f"Unexpected protocol in {name}")
    return data


def load_rss2027_protocol() -> Protocol:
    return Protocol(rubric=_load_yaml("rubric.yaml"), timeline=_load_yaml("timeline.yaml"))


_axes = load_rss2027_protocol()["rubric"]["axes"]
VALUE_OF_HYPOTHESIS_LABELS: dict[int, str] = _axes["value_of_hypothesis"]["labels"]
FEASIBILITY_OF_CONCLUSION_LABELS: dict[int, str] = _axes["feasibility_of_conclusion"]["labels"]
