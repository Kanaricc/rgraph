"""File-backed experiment store."""

import os
from datetime import datetime, timezone
from pathlib import Path

from .schema import (
    TERMINAL_STATUSES,
    absolute_path,
    dump_record,
    load_document,
    require_effort,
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


AGENTS_TEMPLATE = """# rgraph 实验工作目录

本目录属于 rgraph 实验 `{experiment_id}`。

开始工作前，先用 rgraph 读取之前的实验结果和 handoff 文档，理解全貌：

1. 运行 `rgraph show {experiment_id}` 查看实验主题、描述、共识、工作目录和里程碑。
2. 对有 handoff 的里程碑，按其中的 `handoff` 路径阅读交接手册。
3. 理解全貌后再继续工作。

只在本实验的 `working_dirs` 内读写，其他目录视为只读。

milestone 是必须交付的关键结果。title 必须写成可判断是否达成的结果条件（例如「X 指标达到 Y」），不写做法、一次尝试或任务/产出物（如「产出测量数据」「搭脚本」）。

每个 milestone 有 effort，表示允许的最大失败次数：0 表示只尝试一次，失败就放弃并停下任务等用户；-1 表示不达目的誓不罢休。一个达成 milestone 的方案整体失败后，算一次失败。

consensus 只记录用户和 agent 明确讨论并同意的共识点；agent 不得单方面写入自己假设的共识。

交接手册（handoff）是交给下一个 agent 的 markdown 文档，写到足以让没有上下文的新 agent 继续工作：

- 开头写生成日期和时间；说明内容只在当时成立，行动前先重新核查当前状态（文件、分支、rgraph 记录等）。
- 概括当前会话和进展、关键结论，让新 agent 凭工作目录和这份 markdown 能理解整个实验目的、复现实验并继续工作。
- 已有的计划、报告、数据、commit 等内容只引用路径或 URL，不重复抄写。
- 如果下一步需要调用特定 skill，列出建议使用的 skill。
- 不写 API key、密码等敏感信息。
- 用户指定了下一阶段关注点时，按该关注点裁剪内容。

开始一个 milestone 时，用 `rgraph milestone start {experiment_id} <N>` 标记为进行中。

每结束一个 milestone，立即用 rgraph 更新结果：

- 写入状态、结论和交接手册：`rgraph milestone complete {experiment_id} <N> --status success|failed --conclusion "<简要结论>" --handoff <交接手册路径>`；结果与预期有重大区别时状态算 failed。
- 没干完、要交给下一个 agent 时，标记为暂停并留下 handoff：`rgraph milestone pause {experiment_id} <N> --handoff <交接手册路径>`。
- 追加新共识（仅限用户已确认的）：`rgraph consensus add {experiment_id} "<共识点>"`
- 追加或插入里程碑：`rgraph milestone add {experiment_id} "<标题>" --effort <最大失败次数> [--before <N>]`
- 修改未结束的里程碑：`rgraph milestone edit {experiment_id} <N> [--title "<标题>"] [--effort <最大失败次数>]`
"""


def agents_content(experiment_id):
    return AGENTS_TEMPLATE.format(experiment_id=experiment_id)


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
        target = self.path(record["id"])
        if target.exists():
            raise RgraphError("experiment_exists", f"实验 {record['id']} 已存在。", 4)
        warnings = self.prepare_working_dirs(record)
        try:
            with target.open("x", encoding="utf-8") as stream:
                stream.write(dump_record(record))
        except FileExistsError:
            raise RgraphError("experiment_exists", f"实验 {record['id']} 已存在。", 4) from None
        return record, warnings

    @staticmethod
    def _agents_warning(workdir, agents_path, content):
        return (
            f"工作目录 {workdir} 已存在 AGENTS.md，未写入。请确认是否要使用该目录；"
            f"如果确认继续使用，建议把以下内容加入 {agents_path}：\n\n{content}"
        )

    def prepare_working_dirs(self, record):
        warnings = []
        content = agents_content(record["id"])
        for directory in record["working_dirs"]:
            workdir = Path(directory)
            agents_path = workdir / "AGENTS.md"
            if agents_path.exists():
                warnings.append(self._agents_warning(workdir, agents_path, content))
                continue
            workdir.mkdir(parents=True, exist_ok=True)
            try:
                with agents_path.open("x", encoding="utf-8") as stream:
                    stream.write(content)
            except FileExistsError:
                warnings.append(self._agents_warning(workdir, agents_path, content))
        return warnings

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

    def add_milestone(self, experiment_id, title, effort, before=None):
        record = self.load(experiment_id)
        try:
            effort = require_effort(effort, "effort")
        except ValueError as exc:
            raise RgraphError("invalid_arguments", str(exc), 2) from exc
        milestone = {
            "title": self._text(title, "里程碑标题"),
            "effort": effort,
            "status": "not_started",
            "conclusion": None,
            "handoff": None,
        }
        milestones = record["milestones"]
        if before is None:
            milestones.append(milestone)
            index = len(milestones)
        else:
            if not 1 <= before <= len(milestones):
                raise RgraphError("milestone_not_found", f"实验 {experiment_id} 没有序号为 {before} 的里程碑。", 3)
            for offset, existing in enumerate(milestones[before - 1 :], start=before):
                if existing["status"] in TERMINAL_STATUSES:
                    raise RgraphError(
                        "invalid_status_transition",
                        f"不能插入到已结束里程碑 {offset}（{existing['status']}）之前。",
                        4,
                    )
            milestones.insert(before - 1, milestone)
            index = before
        self.save(record)
        return record, index

    def edit_milestone(self, experiment_id, index, title=None, effort=None):
        if title is None and effort is None:
            raise RgraphError("invalid_arguments", "至少需要提供 --title 或 --effort 之一。", 2)
        record = self.load(experiment_id)
        if not 1 <= index <= len(record["milestones"]):
            raise RgraphError("milestone_not_found", f"实验 {experiment_id} 没有序号为 {index} 的里程碑。", 3)
        milestone = record["milestones"][index - 1]
        if milestone["status"] in TERMINAL_STATUSES:
            raise RgraphError(
                "invalid_status_transition",
                f"里程碑 {index} 已结束（{milestone['status']}），不能修改。",
                4,
            )
        if title is not None:
            title = self._text(title, "里程碑标题")
        if effort is not None:
            try:
                effort = require_effort(effort, "effort")
            except ValueError as exc:
                raise RgraphError("invalid_arguments", str(exc), 2) from exc
        if title is not None:
            milestone["title"] = title
        if effort is not None:
            milestone["effort"] = effort
        return self.save(record)

    def start_milestone(self, experiment_id, index):
        record = self.load(experiment_id)
        if not 1 <= index <= len(record["milestones"]):
            raise RgraphError("milestone_not_found", f"实验 {experiment_id} 没有序号为 {index} 的里程碑。", 3)
        milestone = record["milestones"][index - 1]
        if milestone["status"] in TERMINAL_STATUSES:
            raise RgraphError(
                "invalid_status_transition",
                f"里程碑 {index} 已结束（{milestone['status']}），不能重新开始。",
                4,
            )
        milestone["status"] = "active"
        return self.save(record)

    def pause_milestone(self, experiment_id, index, handoff):
        record = self.load(experiment_id)
        if not 1 <= index <= len(record["milestones"]):
            raise RgraphError("milestone_not_found", f"实验 {experiment_id} 没有序号为 {index} 的里程碑。", 3)
        milestone = record["milestones"][index - 1]
        if milestone["status"] not in ("active", "paused"):
            raise RgraphError(
                "invalid_status_transition",
                f"里程碑 {index} 当前状态为 {milestone['status']}，不能暂停。",
                4,
            )
        if handoff is not None:
            try:
                milestone["handoff"] = absolute_path(handoff, "handoff 路径")
            except ValueError as exc:
                raise RgraphError("invalid_arguments", str(exc), 2) from exc
        milestone["status"] = "paused"
        return self.save(record)

    def complete_milestone(self, experiment_id, index, status, conclusion, handoff):
        record = self.load(experiment_id)
        if not 1 <= index <= len(record["milestones"]):
            raise RgraphError("milestone_not_found", f"实验 {experiment_id} 没有序号为 {index} 的里程碑。", 3)
        if status not in TERMINAL_STATUSES:
            raise RgraphError("invalid_arguments", "status 必须是 success 或 failed。", 2)
        conclusion = self._text(conclusion, "里程碑结论")
        try:
            handoff = absolute_path(handoff, "handoff 路径")
        except ValueError as exc:
            raise RgraphError("invalid_arguments", str(exc), 2) from exc
        milestone = record["milestones"][index - 1]
        milestone["status"] = status
        milestone["conclusion"] = conclusion
        milestone["handoff"] = handoff
        return self.save(record)
