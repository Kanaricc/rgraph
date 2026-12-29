"""Command line interface for rgraph."""

import argparse
import json
import os
import sys
import unicodedata
from pathlib import Path

from . import __version__
from .helptext import COMMANDS, GLOBAL_NOTE, OVERVIEW, SUBCOMMANDS
from .schema import TERMINAL_STATUSES, load_document, validate_draft
from .store import RgraphError, Store

STATUS_SYMBOLS = {"not_started": " ", "active": ">", "paused": "~", "success": "✓", "failed": "✗"}
STATUS_LABELS = {"not_started": "未开始", "active": "进行中", "paused": "暂停", "success": "成功", "failed": "失败"}


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("formatter_class", argparse.RawDescriptionHelpFormatter)
        super().__init__(*args, **kwargs)

    def error(self, message):
        raise RgraphError("invalid_arguments", message, 2)


def add_command(commands, name):
    short, description, details = COMMANDS[name]
    return commands.add_parser(
        name,
        help=short,
        description=description,
        epilog=f"{details.rstrip()}\n\n{GLOBAL_NOTE}",
    )


def add_subcommand(commands, key):
    short, description, details = SUBCOMMANDS[key]
    return commands.add_parser(
        key[1],
        help=short,
        description=description,
        epilog=f"{details.rstrip()}\n\n{GLOBAL_NOTE}",
    )


def parser():
    root = Parser(
        prog="rgraph",
        description="管理扁平化的 YAML 实验记录。",
        epilog=OVERVIEW,
    )
    root.add_argument("--store", metavar="DIR", help="存储目录；默认 $RGRAPH_HOME 或 ~/.rgraph")
    root.add_argument("--json", action="store_true", help="输出 JSON")
    root.add_argument("--version", action="version", version=f"rgraph {__version__}")
    commands = root.add_subparsers(dest="command", required=True)

    create = add_command(commands, "create")
    create.add_argument("--file", required=True, metavar="PATH", help="草稿 YAML 文件；- 表示标准输入")

    add_command(commands, "list")

    show = add_command(commands, "show")
    show.add_argument("id", metavar="ID", help="实验 id，形如 20261221-ant-her-sampling")

    consensus = add_command(commands, "consensus")
    consensus_commands = consensus.add_subparsers(dest="consensus_command", required=True)
    consensus_add = add_subcommand(consensus_commands, ("consensus", "add"))
    consensus_add.add_argument("id", metavar="ID", help="实验 id")
    consensus_add.add_argument("text", metavar="TEXT", help="共识点内容")

    milestone = add_command(commands, "milestone")
    milestone_commands = milestone.add_subparsers(dest="milestone_command", required=True)
    milestone_add = add_subcommand(milestone_commands, ("milestone", "add"))
    milestone_add.add_argument("id", metavar="ID", help="实验 id")
    milestone_add.add_argument("title", metavar="TITLE", help="可判断是否达成的结果条件，不写做法、尝试或产出物")
    milestone_add.add_argument("--effort", type=int, default=0, metavar="N",
                               help="允许的最大失败次数：>= 0，或 -1（不达目的誓不罢休）；默认 0")
    milestone_add.add_argument("--before", type=int, default=None, metavar="N",
                               help="插入到已有里程碑 N 之前（不能插在已结束里程碑之前）")
    milestone_edit = add_subcommand(milestone_commands, ("milestone", "edit"))
    milestone_edit.add_argument("id", metavar="ID", help="实验 id")
    milestone_edit.add_argument("index", type=int, metavar="N", help="里程碑序号，从 1 开始")
    milestone_edit.add_argument("--title", metavar="TITLE", help="新的里程碑标题（可判断是否达成的结果条件）")
    milestone_edit.add_argument("--effort", type=int, metavar="N",
                                help="允许的最大失败次数：>= 0，或 -1（不达目的誓不罢休）")
    milestone_start = add_subcommand(milestone_commands, ("milestone", "start"))
    milestone_start.add_argument("id", metavar="ID", help="实验 id")
    milestone_start.add_argument("index", type=int, metavar="N", help="里程碑序号，从 1 开始")
    milestone_pause = add_subcommand(milestone_commands, ("milestone", "pause"))
    milestone_pause.add_argument("id", metavar="ID", help="实验 id")
    milestone_pause.add_argument("index", type=int, metavar="N", help="里程碑序号，从 1 开始")
    milestone_pause.add_argument("--handoff", metavar="PATH", help="交接手册 markdown 路径")
    milestone_complete = add_subcommand(milestone_commands, ("milestone", "complete"))
    milestone_complete.add_argument("id", metavar="ID", help="实验 id")
    milestone_complete.add_argument("index", type=int, metavar="N", help="里程碑序号，从 1 开始")
    milestone_complete.add_argument("--status", choices=TERMINAL_STATUSES, required=True,
                                    help="结束状态：success 或 failed")
    milestone_complete.add_argument("--conclusion", metavar="TEXT", required=True, help="简要结论")
    milestone_complete.add_argument("--handoff", metavar="PATH", required=True, help="交接手册 markdown 路径")
    return root


VALUE_OPTIONS = {"--file", "--title", "--effort", "--before", "--status", "--conclusion", "--handoff"}


def normalize_globals(argv):
    """Move global options ahead of the subcommand."""
    leading, rest = [], []
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--":
            rest.extend(argv[index:])
            break
        if token == "--json":
            leading.append(token)
        elif token == "--store" or token.startswith("--store="):
            leading.append(token)
            if token == "--store" and index + 1 < len(argv):
                index += 1
                leading.append(argv[index])
        elif token in VALUE_OPTIONS:
            rest.append(token)
            if index + 1 < len(argv):
                index += 1
                rest.append(argv[index])
        else:
            rest.append(token)
        index += 1
    return leading + rest


def store_root(args):
    if args.store:
        return Path(args.store).expanduser()
    env = os.environ.get("RGRAPH_HOME")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".rgraph"


def read_draft(source):
    if source == "-":
        return sys.stdin.read()
    return Path(source).read_text(encoding="utf-8")


def execute(args):
    store = Store(store_root(args))
    if args.command == "create":
        try:
            draft = validate_draft(load_document(read_draft(args.file)))
        except ValueError as exc:
            raise RgraphError("invalid_experiment", str(exc), 2) from exc
        return store.create(draft)
    if args.command == "list":
        return store.records(), []
    if args.command == "show":
        return store.load(args.id), []
    if args.command == "consensus":
        return store.add_consensus(args.id, args.text), []
    if args.milestone_command == "add":
        record, index = store.add_milestone(args.id, args.title, args.effort, before=args.before)
        return {"index": index, "record": record}, []
    if args.milestone_command == "edit":
        return store.edit_milestone(args.id, args.index, title=args.title, effort=args.effort), []
    if args.milestone_command == "start":
        return store.start_milestone(args.id, args.index), []
    if args.milestone_command == "pause":
        return store.pause_milestone(args.id, args.index, args.handoff), []
    return store.complete_milestone(args.id, args.index, args.status, args.conclusion, args.handoff), []


def display_width(text):
    return sum(
        0 if unicodedata.combining(char) else
        2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        for char in text
    )


def pad(text, width):
    return text + " " * max(0, width - display_width(text))


def preview(text, limit=60):
    line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return line if len(line) <= limit else line[: limit - 1] + "…"


def indented(text, prefix="  "):
    lines = text.splitlines() or [""]
    return "\n".join(prefix + line if line else "" for line in lines)


def print_list(records):
    rows = []
    for record in records:
        done = sum(1 for item in record["milestones"] if item["status"] in TERMINAL_STATUSES)
        rows.append((record["id"], preview(record["topic"]), f"{done}/{len(record['milestones'])}"))
    header = ("ID", "主题", "里程碑")
    widths = [max(display_width(row[column]) for row in (header, *rows)) for column in range(3)]
    for row in (header, *rows):
        print("  ".join(pad(cell, widths[column]) for column, cell in enumerate(row)).rstrip())


def print_show(record):
    print(f"实验 {record['id']}")
    print("\n主题\n" + indented(record["topic"]))
    print("\n描述\n" + indented(record["description"]))

    print("\n工作目录（可写；其余目录只读）")
    if record["working_dirs"]:
        for path in record["working_dirs"]:
            print(f"  {path}")
    else:
        print("  （无）")

    print("\n资源估计")
    if record["resources"]:
        width = max(display_width(key) for key in record["resources"])
        for key, value in record["resources"].items():
            lines = value.splitlines() or [""]
            print("  " + pad(key, width) + "  " + lines[0])
            for line in lines[1:]:
                print("  " + " " * width + "  " + line)
    else:
        print("  （无）")

    print("\n共识")
    if record["consensus"]:
        for index, text in enumerate(record["consensus"], start=1):
            lines = text.splitlines() or [""]
            print(f"  {index}. {lines[0]}")
            for line in lines[1:]:
                print("     " + line)
    else:
        print("  （无）")

    print("\n里程碑")
    if record["milestones"]:
        for index, item in enumerate(record["milestones"], start=1):
            status = item["status"]
            title_lines = item["title"].splitlines() or [""]
            print(f"  [{STATUS_SYMBOLS[status]}] {index}. {title_lines[0]}（{STATUS_LABELS[status]}，effort={item['effort']}）")
            for line in title_lines[1:]:
                print("      " + line)
            if item["conclusion"] is not None:
                print("      结论：" + item["conclusion"].replace("\n", "\n      "))
            if item["handoff"] is not None:
                print(f"      handoff：{item['handoff']}")
    else:
        print("  （无）")


def render(args, result):
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    command = args.command
    if command == "create":
        print(result["id"])
    elif command == "list":
        print_list(result)
    elif command == "show":
        print_show(result)
    elif command == "consensus":
        print(f"OK {result['id']}")
    elif args.milestone_command == "add":
        print(result["index"])
    else:
        print(f"OK {result['id']} {args.index}")


def report_error(code, message, json_mode):
    if json_mode:
        print(json.dumps({"error": {"code": code, "message": message}}, ensure_ascii=False), file=sys.stderr)
    else:
        print(f"Error [{code}]: {message}", file=sys.stderr)


def main(argv=None):
    raw = list(sys.argv[1:] if argv is None else argv)
    json_mode = "--json" in raw
    try:
        args = parser().parse_args(normalize_globals(raw))
        json_mode = args.json
        result, warnings = execute(args)
        for warning in warnings:
            print(f"警告：{warning}", file=sys.stderr)
        render(args, result)
        return 0
    except RgraphError as exc:
        report_error(exc.code, str(exc), json_mode)
        return exc.exit_code
    except (OSError, UnicodeError) as exc:
        report_error("execution_error", str(exc), json_mode)
        return 1


if __name__ == "__main__":
    sys.exit(main())
