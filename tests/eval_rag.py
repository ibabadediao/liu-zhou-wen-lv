"""
RAG 检索评测脚本: 定量对比「纯向量」与「混合检索(BM25+向量+RRF)」的召回质量。

用法:
    python tests/eval_rag.py                # 跑完整评测并输出对比表
    python tests/eval_rag.py --show-fail    # 额外列出未命中条目, 便于修标注/调参
    python tests/eval_rag.py --k 6          # 指定 top-k

指标:
- hit@k     : 期望文件是否至少有一个进入 top-k(衡量"能不能找到")
- recall@k  : 期望文件被召回的比例(衡量"找全没有")
- MRR       : 第一个命中结果排名的倒数均值(衡量"排得靠不靠前")

不依赖人工逐个看答案, 也不需要 LLM 判分, 几十秒即可跑完, 适合每次改检索/切分/提示词后回归。
"""

import argparse
import json
import os
import sys
from pathlib import Path

# 允许直接以脚本方式运行(python tests/eval_rag.py)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from rag.hybrid_retriever import HybridRetriever          # noqa: E402
from rag.vector_store import get_vector_store_service    # noqa: E402

GOLDEN_PATH = Path(__file__).parent / "golden_set.json"


def _basenames(docs) -> list[str]:
    return [os.path.basename(d.metadata.get("source", "")) for d in docs]


def _score_item(expected: list[str], got: list[str]) -> tuple[bool, float, float]:
    """返回 (是否命中, 召回率, 倒数排名)"""
    exp = set(expected)
    got_set = set(got)
    hit = bool(exp & got_set)
    recall = len(exp & got_set) / len(exp) if exp else 0.0

    reciprocal_rank = 0.0
    for rank, name in enumerate(got, 1):
        if name in exp:
            reciprocal_rank = 1.0 / rank
            break
    return hit, recall, reciprocal_rank


def evaluate(retrieve_fn, items: list[dict], k: int) -> dict:
    """跑一遍检索, 汇总整体与分组指标"""
    rows = []
    for item in items:
        docs = retrieve_fn(item["question"], k)
        got = _basenames(docs)
        hit, recall, rr = _score_item(item["expected"], got)
        rows.append({
            "id": item["id"],
            "question": item["question"],
            "type": item.get("type", "未分类"),
            "hit": hit,
            "recall": recall,
            "rr": rr,
            "got": got,
            "expected": item["expected"],
        })

    def agg(subset: list[dict]) -> dict:
        n = len(subset) or 1
        return {
            "n": len(subset),
            "hit": sum(r["hit"] for r in subset) / n,
            "recall": sum(r["recall"] for r in subset) / n,
            "mrr": sum(r["rr"] for r in subset) / n,
        }

    by_type = {}
    for row in rows:
        by_type.setdefault(row["type"], []).append(row)

    return {
        "overall": agg(rows),
        "by_type": {t: agg(v) for t, v in by_type.items()},
        "rows": rows,
    }


def _print_table(title: str, vec: dict, hyb: dict) -> None:
    print(f"\n{'=' * 68}")
    print(f"  {title}  (top-k 检索评测)")
    print(f"{'=' * 68}")
    print(f"{'指标':<26}{'纯向量':>12}{'混合检索':>12}{'变化':>12}")
    print("-" * 68)

    def row(label: str, a: float, b: float, pct: bool = True) -> None:
        delta = b - a
        if pct:
            print(f"{label:<26}{a:>11.1%}{b:>12.1%}{delta:>+11.1%}")
        else:
            print(f"{label:<26}{a:>11.3f}{b:>12.3f}{delta:>+11.3f}")

    row("Hit@k (整体命中率)", vec["overall"]["hit"], hyb["overall"]["hit"])
    row("Recall (召回率)", vec["overall"]["recall"], hyb["overall"]["recall"])
    row("MRR (排名质量)", vec["overall"]["mrr"], hyb["overall"]["mrr"], pct=False)

    print("-" * 68)
    print("按提问类型分组:")
    for type_name in sorted(set(vec["by_type"]) | set(hyb["by_type"])):
        v = vec["by_type"].get(type_name)
        h = hyb["by_type"].get(type_name)
        if not v or not h:
            continue
        print(f"  {type_name} (n={v['n']})")
        row("    Hit", v["hit"], h["hit"])
        row("    MRR", v["mrr"], h["mrr"], pct=False)


def _print_failures(result: dict, label: str) -> None:
    fails = [r for r in result["rows"] if not r["hit"]]
    print(f"\n[{label}] 未命中 {len(fails)} 条:")
    for row in fails:
        print(f"  #{row['id']} {row['question']}")
        print(f"      期望: {row['expected']}")
        print(f"      实得: {row['got']}")


def main() -> int:
    parser = argparse.ArgumentParser(description="RAG 检索评测")
    parser.add_argument("--k", type=int, default=None, help="top-k, 缺省读 golden_set.json 的 k")
    parser.add_argument("--show-fail", action="store_true", help="列出未命中条目")
    args = parser.parse_args()

    golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    items = golden["items"]
    k = args.k or golden.get("k", 4)

    vs = get_vector_store_service()
    hybrid = HybridRetriever(vs)

    # 基线: 改动前的纯向量检索(不带门禁, 保证与历史行为一致)
    def vector_retrieve(query: str, top_k: int):
        return vs.vector_store.similarity_search(query, k=top_k)

    print(f"评测集: {len(items)} 条 | top-k = {k} | 资料块总数 = {vs.vector_store._collection.count()}")

    vec_result = evaluate(vector_retrieve, items, k)
    hyb_result = evaluate(hybrid.retrieve, items, k)

    _print_table("纯向量 vs 混合检索", vec_result, hyb_result)

    if args.show_fail:
        _print_failures(vec_result, "纯向量")
        _print_failures(hyb_result, "混合检索")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
