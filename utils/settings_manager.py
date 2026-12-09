"""
配置在线管理: 管理后台读取/修改 config/*.yml 与 prompts/*.txt
- 只开放白名单字段, 避免任意改写配置文件
- 采用逐行替换写回, 保留 yaml 中的注释与顺序
- k 会同步更新内存中的配置(检索器每次调用都读取), 其余项需重启后端生效
"""
import os

import yaml

from utils.config_handler import chroma_config, rag_config
from utils.path_tool import get_abs_path

CONFIG_DIR = get_abs_path("config")
PROMPTS_DIR = get_abs_path("prompts")

# 可编辑字段白名单: 文件与校验规则
FIELDS = [
    {
        "key": "chat_model_name",
        "file": "rag.yml",
        "label": "对话模型",
        "type": "text",
        "hot": False,
    },
    {
        "key": "embedding_model_name",
        "file": "rag.yml",
        "label": "嵌入模型",
        "type": "text",
        "hot": False,
    },
    {
        "key": "k",
        "file": "chroma.yml",
        "label": "检索条数 k",
        "type": "int",
        "min": 1,
        "max": 20,
        "hot": True,
    },
    {
        "key": "chunk_size",
        "file": "chroma.yml",
        "label": "文本块大小",
        "type": "int",
        "min": 100,
        "max": 2000,
        "hot": False,
    },
    {
        "key": "chunk_overlap",
        "file": "chroma.yml",
        "label": "文本块重叠",
        "type": "int",
        "min": 0,
        "max": 500,
        "hot": False,
    },
]

PROMPTS = [
    ("tour_prompt.txt", "景点咨询"),
    ("food_prompt.txt", "美食推荐"),
    ("itinerary_prompt.txt", "行程规划"),
    ("rag_summarize_prompt.txt", "知识库总结"),
    ("router_prompt.txt", "意图路由"),
    ("chitchat_prompt.txt", "闲聊"),
]

# 修改后需要重启才能生效的字段提示
RESTART_HINT = "除「检索条数 k」外的配置需重启后端才会生效"


def _read_yaml(filename: str) -> dict:
    with open(os.path.join(CONFIG_DIR, filename), "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _write_scalar(filename: str, key: str, value) -> None:
    """逐行替换 yaml 中的标量值, 保留注释; 写回前校验整体仍可解析"""
    path = os.path.join(CONFIG_DIR, filename)
    with open(path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    replaced = False
    for i, line in enumerate(lines):
        name = line.split(":", 1)[0].strip()
        if ":" not in line or name != key:
            continue
        comment = ""
        if "#" in line:
            comment = "  " + line[line.index("#"):].strip()
        lines[i] = f"{key}: {value}{comment}\n"
        replaced = True
        break

    if not replaced:
        lines.append(f"{key}: {value}\n")

    text = "".join(lines)
    yaml.safe_load(text)  # 解析失败会抛异常, 此时不落盘
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def get_settings() -> dict:
    """返回可编辑字段的当前值 + 提示词列表"""
    rag = _read_yaml("rag.yml")
    chroma = _read_yaml("chroma.yml")

    values = []
    for field in FIELDS:
        source = rag if field["file"] == "rag.yml" else chroma
        values.append({
            "key": field["key"],
            "label": field["label"],
            "type": field["type"],
            "hot": field["hot"],
            "min": field.get("min"),
            "max": field.get("max"),
            "value": source.get(field["key"]),
        })

    return {"fields": values, "restart_hint": RESTART_HINT}


def save_settings(raw_values: dict) -> dict:
    """按白名单校验并写回配置, 返回是否需要重启"""
    specs = {f["key"]: f for f in FIELDS}
    saved, restart_required = [], False

    for key, raw in (raw_values or {}).items():
        spec = specs.get(key)
        if not spec:
            continue

        if spec["type"] == "int":
            try:
                value = int(str(raw).strip())
            except (TypeError, ValueError):
                raise ValueError(f"「{spec['label']}」必须是整数")
            if not spec["min"] <= value <= spec["max"]:
                raise ValueError(f"「{spec['label']}」需在 {spec['min']}-{spec['max']} 之间")
        else:
            value = str(raw or "").strip()
            if not value:
                raise ValueError(f"「{spec['label']}」不能为空")

        _write_scalar(spec["file"], key, value)
        saved.append(key)
        if not spec["hot"]:
            restart_required = True

    # 同步内存配置: k 立即生效(检索器每次调用读取), 其余仅保持文件一致
    _reload_memory_configs()

    return {"saved": saved, "restart_required": restart_required}


def _reload_memory_configs():
    """刷新共享配置字典(保持对象引用不变, 让已导入的模块读到新值)"""
    rag_config.clear()
    rag_config.update(_read_yaml("rag.yml"))
    chroma_config.clear()
    chroma_config.update(_read_yaml("chroma.yml"))


def list_prompts() -> list[dict]:
    """列出可编辑的提示词文件及内容"""
    result = []
    for name, label in PROMPTS:
        path = os.path.join(PROMPTS_DIR, name)
        content = ""
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
        result.append({"name": name, "label": label, "content": content})
    return result


def save_prompt(name: str, content: str) -> dict:
    """写入提示词文件, 需重启生效(Agent 在启动时加载提示词)"""
    if name not in {n for n, _ in PROMPTS}:
        raise FileNotFoundError(name)
    if not (content or "").strip():
        raise ValueError("提示词内容不能为空")

    path = os.path.join(PROMPTS_DIR, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return {"saved": name, "restart_required": True}
