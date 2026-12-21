"""Structure validation and YAML I/O for experiment records."""

import os
import re
from datetime import datetime

import yaml
from yaml.constructor import ConstructorError


ID_PATTERN = re.compile(r"^([0-9]{8})-[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
DRAFT_FIELDS = {"id", "topic", "description", "working_dirs", "resources", "consensus", "milestones"}
RECORD_FIELDS = DRAFT_FIELDS | {"created_at", "updated_at"}
MILESTONE_STATUSES = ("not_started", "active", "paused", "success", "failed")
TERMINAL_STATUSES = ("success", "failed")


class ExperimentLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys."""

    def construct_mapping(self, node, deep=False):
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in mapping:
                raise ConstructorError(None, None, f"重复字段：{key}", key_node.start_mark)
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


class ExperimentDumper(yaml.SafeDumper):
    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


def _represent_string(dumper, value):
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


ExperimentDumper.add_representer(str, _represent_string)


def load_document(text):
    try:
        data = yaml.load(text, Loader=ExperimentLoader)
    except yaml.YAMLError as exc:
        raise ValueError(f"必须是有效的单个 YAML 文档：{exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("顶层必须是对象。")
    return data


def dump_record(record):
    return yaml.dump(
        record,
        Dumper=ExperimentDumper,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        indent=2,
        width=100,
    )


def require_text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} 必须是非空字符串。")
    return value


def require_effort(value, label):
    if type(value) is not int or value < -1:
        raise ValueError(f"{label} 必须是 >= 0 的整数，或 -1（不达目的誓不罢休）。")
    return value


def absolute_path(value, label):
    return os.path.abspath(os.path.expanduser(require_text(value, label)))


def validate_id(value):
    if not isinstance(value, str):
        raise ValueError("id 必须是字符串。")
    match = ID_PATTERN.fullmatch(value)
    if not match:
        raise ValueError("id 必须形如 YYYYMMDD-english-slug：小写英文字母、数字和单个连字符，slug 以字母开头。")
    try:
        datetime.strptime(match.group(1), "%Y%m%d")
    except ValueError:
        raise ValueError(f"id 中的日期不合法：{match.group(1)}。") from None
    return value


def _check_keys(data, required, allowed, path):
    if not isinstance(data, dict):
        raise ValueError(f"{path} 必须是对象。")
    missing = sorted(required - data.keys())
    if missing:
        raise ValueError(f"{path} 缺少字段：{', '.join(missing)}。")
    unknown = sorted(str(key) for key in data.keys() if key not in allowed)
    if unknown:
        raise ValueError(f"{path} 包含未知字段：{', '.join(unknown)}。")


def _string_list(value, path, transform=require_text):
    if not isinstance(value, list):
        raise ValueError(f"{path} 必须是列表。")
    return [transform(item, f"{path}[{index}]") for index, item in enumerate(value)]


def _resources(value):
    if not isinstance(value, dict):
        raise ValueError("resources 必须是对象。")
    resources = {}
    for key, item in value.items():
        require_text(key, "resources 的键")
        resources[key] = require_text(item, f"resources.{key}")
    return resources


def _milestones(value, stored):
    if not isinstance(value, list):
        raise ValueError("milestones 必须是列表。")
    allowed = {"title", "effort", "status", "conclusion", "handoff"} if stored else {"title", "effort"}
    milestones = []
    for index, item in enumerate(value):
        path = f"milestones[{index}]"
        _check_keys(item, {"title"}, allowed, path)
        title = require_text(item["title"], f"{path}.title")
        effort = require_effort(item.get("effort", 0), f"{path}.effort")
        if not stored:
            milestones.append({
                "title": title,
                "effort": effort,
                "status": "not_started",
                "conclusion": None,
                "handoff": None,
            })
            continue
        status = item.get("status")
        if status not in MILESTONE_STATUSES:
            raise ValueError(f"{path}.status 必须是 {'、'.join(MILESTONE_STATUSES)} 之一。")
        conclusion = item.get("conclusion")
        handoff = item.get("handoff")
        if conclusion is not None:
            conclusion = require_text(conclusion, f"{path}.conclusion")
        if handoff is not None:
            handoff = require_text(handoff, f"{path}.handoff")
        if status in TERMINAL_STATUSES:
            if conclusion is None or handoff is None:
                raise ValueError(f"{path} 状态为 {status} 时必须同时有 conclusion 和 handoff。")
        else:
            if conclusion is not None:
                raise ValueError(f"{path} 状态为 {status} 时不能有 conclusion。")
            if status == "not_started" and handoff is not None:
                raise ValueError(f"{path} 状态为 not_started 时不应有 handoff。")
        milestones.append({
            "title": title,
            "effort": effort,
            "status": status,
            "conclusion": conclusion,
            "handoff": handoff,
        })
    return milestones


def validate_draft(data):
    _check_keys(data, {"id", "topic", "description"}, DRAFT_FIELDS, "实验")
    return {
        "id": validate_id(data["id"]),
        "topic": require_text(data["topic"], "topic"),
        "description": require_text(data["description"], "description"),
        "working_dirs": _string_list(data.get("working_dirs", []), "working_dirs", absolute_path),
        "resources": _resources(data.get("resources", {})),
        "consensus": _string_list(data.get("consensus", []), "consensus"),
        "milestones": _milestones(data.get("milestones", []), stored=False),
    }


def validate_record(data):
    _check_keys(data, RECORD_FIELDS, RECORD_FIELDS, "实验")
    return {
        "id": validate_id(data["id"]),
        "topic": require_text(data["topic"], "topic"),
        "description": require_text(data["description"], "description"),
        "working_dirs": _string_list(data["working_dirs"], "working_dirs"),
        "resources": _resources(data["resources"]),
        "consensus": _string_list(data["consensus"], "consensus"),
        "milestones": _milestones(data["milestones"], stored=True),
        "created_at": require_text(data["created_at"], "created_at"),
        "updated_at": require_text(data["updated_at"], "updated_at"),
    }
