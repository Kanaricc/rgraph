"""File-backed experiment store."""

import os
from datetime import datetime, timezone
from pathlib import Path

from .schema import (
    absolute_path,
    dump_record,
    load_document,
    require_text,
    validate_id,
    validate_record,
)


class RgraphError(Exception):
    def __init__(self, code, message, exit_code=4):
        super().__init__(message)
        self.code = code
        self.exit_code = exit_code


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


class Store:
    def __init__(self, root):
        self.root = Path(root).expanduser()

    def path(self, experiment_id):
        return self.root / f"{experiment_id}.yaml"

    @staticmethod
    def checked_id(value):
        try:
            return validate_id(value)
        except ValueError as exc:
            raise RgraphError("invalid_arguments", str(exc), 2) from exc

    def create(self, draft):
        record = dict(draft)
        now = timestamp()
        record["created_at"] = now
        record["updated_at"] = now
        self.root.mkdir(parents=True, exist_ok=True)
        try:
            with self.path(record["id"]).open("x", encoding="utf-8") as stream:
                stream.write(dump_record(record))
        except FileExistsError:
            raise RgraphError("experiment_exists", f"实验 {record['id']} 已存在。", 4) from None
        return record

    def load(self, experiment_id):
        experiment_id = self.checked_id(experiment_id)
        path = self.path(experiment_id)
        if not path.is_file():
            raise RgraphError("experiment_not_found", f"实验 {experiment_id} 不存在。", 3)
        try:
            record = validate_record(load_document(path.read_text(encoding="utf-8")))
        except ValueError as exc:
            raise RgraphError("invalid_experiment", f"实验文件 {path} 无效：{exc}", 1) from exc
        if record["id"] != experiment_id:
            raise RgraphError("invalid_experiment", f"实验文件 {path} 的 id 与文件名不一致。", 1)
        return record

    def save(self, record):
        record["updated_at"] = timestamp()
        path = self.path(record["id"])
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        try:
            temporary.write_text(dump_record(record), encoding="utf-8")
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()
        return record

    def records(self):
        if not self.root.is_dir():
            return []
        return [self.load(path.stem) for path in sorted(self.root.glob("*.yaml"))]

    @staticmethod
    def _text(value, label):
        try:
            return require_text(value, label)
        except ValueError as exc:
            raise RgraphError("invalid_arguments", str(exc), 2) from exc

    def add_consensus(self, experiment_id, text):
        record = self.load(experiment_id)
        record["consensus"].append(self._text(text, "共识点"))
        return self.save(record)

    def add_milestone(self, experiment_id, title):
        record = self.load(experiment_id)
        record["milestones"].append({
            "title": self._text(title, "里程碑标题"),
            "conclusion": None,
            "handoff": None,
        })
        self.save(record)
        return record, len(record["milestones"])

    def complete_milestone(self, experiment_id, index, conclusion, handoff):
        record = self.load(experiment_id)
        if not 1 <= index <= len(record["milestones"]):
            raise RgraphError("milestone_not_found", f"实验 {experiment_id} 没有序号为 {index} 的里程碑。", 3)
        conclusion = self._text(conclusion, "里程碑结论")
        try:
            handoff = absolute_path(handoff, "handoff 路径")
        except ValueError as exc:
            raise RgraphError("invalid_arguments", str(exc), 2) from exc
        milestone = record["milestones"][index - 1]
        milestone["conclusion"] = conclusion
        milestone["handoff"] = handoff
        return self.save(record)
