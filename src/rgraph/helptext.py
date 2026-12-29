"""CLI help: concepts, workflow, command semantics, and examples."""

OVERVIEW = """扁平化的实验记录：每个实验一个 YAML 文件，按 id 存放在 store 目录。
store 默认 ~/.rgraph，可用 --store DIR 或环境变量 RGRAPH_HOME 指定。
工具只管理记录本身，不执行实验，也不检查工作目录或 handoff 文件是否存在。

实验 id 形如 20261221-ant-her-sampling：YYYYMMDD（合法日期）+ 连字符 + 小写英文 slug。
slug 以字母开头，只含小写字母、数字和单个连字符；<store>/<id>.yaml 就是该实验。

实验字段：
  id            实验 id，同时是文件名
  topic         实验主题（整个大目标）
  description   大致的实验描述
  working_dirs  可读写的工作目录列表；其他目录只读（prompt 约定，不强制）
  resources     资源估计，自由 {名称: 文本} 映射，例如 time、network
  consensus     用户与 agent 明确达成一致的共识点列表；不得单方面写入
  milestones    有序的关键结果节点列表

milestone 字段：
  title         必须描述可判断是否达成的结果条件（如「X 指标达到 Y」）；
                不写做法、一次尝试或任务/产出物（如「产出测量数据」）
  effort        允许的最大失败次数：>= 0 的整数，或 -1（不达目的誓不罢休）；
                0 表示只尝试一次，失败就放弃并停下任务等用户
  status        not_started / active / paused / success / failed
  conclusion    简要结论；success、failed 时必须存在，其余状态必须为 null
  handoff       交接手册 markdown 路径；success、failed 必填，active、paused 可选，
                not_started 必须为 null；只存路径，不复制、不检查文件是否存在
                （交接内容要求见 rgraph milestone complete --help）
  一个达成 milestone 的方案整体失败后，算一次失败。结果与预期有重大区别时，
  milestone 以 failed 结束。

状态流转：
  not_started --start--> active --pause--> paused --start--> active
  active 或 paused --complete --status success|failed--> success|failed
  paused 用于没干完就要把工作交给下一个 agent：可以有 handoff，不能有 conclusion。
  success、failed 是结束状态，不能再 start 或 pause。

典型流程：
  1. 写一份 draft YAML（字段见 rgraph create --help），再执行 rgraph create --file draft.yaml
  2. rgraph show ID                # 读主题、描述、共识、里程碑和 handoff 路径
  3. rgraph milestone start ID N
  4. rgraph milestone pause ID N --handoff PATH             # 中途交接给下一个 agent
  5. rgraph milestone complete ID N --status success|failed --conclusion TEXT --handoff PATH
  6. rgraph consensus add ID TEXT
     rgraph milestone add ID TITLE [--effort N] [--before N]
     rgraph milestone edit ID N [--title TITLE] [--effort N]

create 时对每个 working_dir：
  * 没有 AGENTS.md：创建目录（如缺失）并写入使用说明。
  * 已有 AGENTS.md：不写入，向 stderr 打印警告和建议加入的内容。

校验只看结构：必填字段、类型、非空文本、id 格式和日期、路径规范化。
不检查工作目录和 handoff 文件是否存在，不检查 handoff 内容是否充分。

输出与自动化：
  --store DIR 和 --json 可以放在子命令前后。
  成功写 stdout，错误写 stderr。--json 输出完整 JSON；错误为
  {"error": {"code": "...", "message": "..."}}。
  退出码：0 成功；1 执行错误；2 参数或校验错误；3 实验或里程碑不存在；
          4 冲突（id 已存在、非法状态流转）。
  每个子命令都有 --help。
"""

GLOBAL_NOTE = "全局选项：--store DIR、--json，可放在子命令前后；详见 rgraph --help。"

HANDOFF_GUIDE = """交接手册（handoff）是给下一个 agent 的 markdown 文档，写的时候尽力满足：
  * 开头写生成日期和时间，并声明内容只在当时成立；行动前重新核查当前状态
    （文件、分支、rgraph 记录等）。
  * 概括当前会话和进展、关键结论，让没有上下文的新 agent 凭工作目录和这份
    markdown 能理解整个实验目的、复现实验并继续工作。
  * 已有的计划、报告、数据、commit 等内容只引用路径或 URL，不重复抄写。
  * 如果下一步需要调用特定 skill，列出建议使用的 skill。
  * 不写 API key、密码等敏感信息。
  * 用户指定了下一阶段关注点时，按该关注点裁剪内容。
"""

COMMANDS = {
    "create": (
        "从 YAML 草稿新建实验",
        "从 YAML 草稿文件新建实验，打印实验 id。",
        """draft 是单个 YAML 文档，顶层只允许以下字段：
  id            必填。形如 20261221-ant-her-sampling：YYYYMMDD（必须是合法日期）
                + 连字符 + 小写英文 slug。slug 以字母开头，只含小写字母、数字和
                单个连字符。
  topic         必填。实验主题（整个大目标），非空字符串。
  description   必填。大致的实验描述，非空字符串，可多行。
  working_dirs  可选。可读写的工作目录列表；~ 和相对路径转为绝对路径。
                目录不存在时会创建；没有 AGENTS.md 时会写入使用说明。
  resources     可选。资源估计 {名称: 文本}，例如 time: 2–3 天、network: 约 200 MB。
                默认只做粗略估计，用户要求时再做严格估计。
  consensus     可选。初始共识点字符串列表；只写用户已确认的共识点。
  milestones    可选。里程碑列表，每项只允许：
                  title   必填，可判断是否达成的结果条件；不写做法、尝试或任务/产出物
                  effort  可选，允许的最大失败次数：>= 0 的整数，或 -1；默认 0

未知字段、重复字段、空文本、非法 id 或非法 effort 返回 invalid_experiment（退出码 2）。
id 已存在返回 experiment_exists（退出码 4），不覆盖原文件。
若某个 working_dir 已有 AGENTS.md，不写入该文件，向 stderr 打印警告和建议内容。
新里程碑的 status 为 not_started，conclusion 和 handoff 为 null。
--file - 读取标准输入。

示例：
  rgraph create --file draft.yaml
  cat draft.yaml | rgraph create --file -""",
    ),
    "list": (
        "列出所有实验",
        "列出 store 中的所有实验。",
        """按 id 升序输出：ID、主题首行、已结束里程碑数/总数
（success 和 failed 算已结束）。store 不存在时只输出表头。

示例：
  rgraph list
  rgraph --json list""",
    ),
    "show": (
        "显示实验记录",
        "显示实验的完整记录。",
        """显示主题、描述、工作目录、资源估计、共识和里程碑。

里程碑状态符号：
  [ ] 未开始   [>] 进行中   [~] 暂停   [✓] 成功   [✗] 失败
每个里程碑行显示 effort；有 conclusion 和 handoff 时会分行显示。
handoff 只显示记录的路径，不读取文件内容。

示例：
  rgraph show 20261221-ant-her-sampling
  rgraph --json show 20261221-ant-her-sampling""",
    ),
    "consensus": (
        "维护共识点",
        "维护实验的共识点。",
        """子命令：
  consensus add ID TEXT   向实验追加一条共识点

共识点是用户与 agent 明确达成一致的内容，按发生顺序追加，写入后不修改、不删除。
agent 不得写入未经用户确认的共识。""",
    ),
    "milestone": (
        "维护里程碑",
        "维护里程碑：追加/插入、修改、开始、暂停、结束。",
        """子命令：
  milestone add ID TITLE [--effort N] [--before N]   追加或插入一个未开始的里程碑，打印序号
  milestone edit ID N [--title TITLE] [--effort N]   修改未结束里程碑的标题或 effort
  milestone start ID N                               标记为进行中，或从暂停恢复
  milestone pause ID N [--handoff PATH]              暂停，准备交给下一个 agent
  milestone complete ID N --status success|failed --conclusion TEXT --handoff PATH

里程碑序号 N 从 1 开始，不删除。支持用 add --before N 插入到未结束里程碑之前，
但禁止插入到已结束（success/failed）里程碑之前，避免历史编号漂移。
milestone 是必须交付的关键结果：title 必须描述可判断是否达成的结果条件，
不写做法、一次尝试，也不写任务或产出物（如「产出测量数据」「搭脚本」）。""",
    ),
}

SUBCOMMANDS = {
    ("consensus", "add"): (
        "追加一条共识点",
        "向实验追加一条用户与 agent 达成的共识点。",
        """ID 是实验 id，TEXT 是共识点内容，必须非空（可多行）。
只写用户明确同意的共识点。写入后不修改、不删除；新的共识继续追加。

示例：
  rgraph consensus add 20261221-ant-her-sampling "baseline 超参不改"
""",
    ),
    ("milestone", "add"): (
        "追加或插入里程碑",
        "追加或插入一个未开始的里程碑，打印序号。",
        """向实验追加一个 status 为 not_started 的里程碑，打印其序号（从 1 开始）。
TITLE 必须非空，描述可判断是否达成的结果条件；不写做法、一次尝试或任务/产出物。

--effort 允许的最大失败次数：>= 0 的整数，或 -1（不达目的誓不罢休）；
默认 0，表示只尝试一次，失败就放弃并停下任务等用户。
一个达成 milestone 的方案整体失败后，算一次失败。

--before N 可选：插入到已有里程碑 N 之前，新里程碑占据序号 N，后续序号顺移。
N 不存在返回 milestone_not_found（退出码 3）；若 N 及其后存在已结束（success/failed）
的里程碑，则禁止插入（invalid_status_transition，退出码 4）。

新里程碑的 conclusion 和 handoff 为 null。

示例：
  rgraph milestone add 20261221-ant-her-sampling "HER 改动在 3 个 seed 上平均回报提升至少 10%" --effort 1
  rgraph milestone add 20261221-ant-her-sampling "先在单 seed 复现基线" --effort 0 --before 2
""",
    ),
    ("milestone", "edit"): (
        "修改里程碑",
        "修改未结束里程碑的 title 或 effort。",
        """修改里程碑 N 的标题和/或最大失败次数。
--title 和 --effort 至少提供一个（否则返回 invalid_arguments，退出码 2）。

只有 not_started、active、paused 状态的里程碑可以修改；
success、failed 已结束，禁止修改（invalid_status_transition，退出码 4）。
序号不存在返回 milestone_not_found（退出码 3）。

示例：
  rgraph milestone edit 20261221-ant-her-sampling 2 --title "单 seed 回报达到 4000" --effort 2
""",
    ),
    ("milestone", "start"): (
        "开始或恢复里程碑",
        "把里程碑标记为进行中（active）。",
        """可用于开始一个未开始的里程碑，或从暂停（paused）恢复；
从 paused 恢复时保留已有 handoff。
success、failed 已经结束，不能 start（invalid_status_transition，退出码 4）。

示例：
  rgraph milestone start 20261221-ant-her-sampling 1
""",
    ),
    ("milestone", "pause"): (
        "暂停里程碑",
        "把里程碑标记为暂停（paused），准备交给下一个 agent。",
        """用于一个 agent 没干完就要交给下一个 agent 的情况。
只有 active 或 paused 的里程碑可以暂停；not_started、success、failed 不行
（invalid_status_transition，退出码 4）。
paused 状态可以有 handoff，但不能有 conclusion。
--handoff PATH 可选：提供时规范化为绝对路径并写入；不提供时保留原值。
路径只记录，不复制文件，也不检查文件是否存在。

示例：
  rgraph milestone pause 20261221-ant-her-sampling 1 --handoff /path/to/handoff-1.md

""" + HANDOFF_GUIDE,
    ),
    ("milestone", "complete"): (
        "结束里程碑",
        "结束一个里程碑：写入状态、结论和 handoff 路径。",
        """写入 status、conclusion 和 handoff。

参数：
  ID           实验 id
  N            里程碑序号（从 1 开始）
  --status     必填。success = 达到预期结果；failed = 结果与预期有重大区别
  --conclusion 必填。简要结论，非空字符串
  --handoff    必填。交接手册 markdown 路径，非空；规范化为绝对路径，只记录，
               不检查文件是否存在

可对同一里程碑重复调用，覆盖 status、conclusion、handoff。
success 和 failed 必须有 conclusion 和 handoff。
序号不存在返回 milestone_not_found（退出码 3）。

示例：
  rgraph milestone complete 20261221-ant-her-sampling 1 --status success --conclusion "1M steps 达到 4500 ± 120" --handoff /path/handoff-1.md

""" + HANDOFF_GUIDE,
    ),
}
