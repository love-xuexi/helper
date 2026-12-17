import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.rag.manager import manager
from app.rag.pipeline import Search, search


def evaluate():
    manager.start()
    try:
        assert all(manager.stats(k)["status"] == "ready" for k in ("paper", "aiops"))
        cases = json.loads(Path(__file__).with_name("eval_dataset.json").read_text("utf8"))
        lines = [
            "# 本地检索评估",
            "",
            "10 篇文档，25 条相关问题和 5 条无关问题。取前 5 个片段，以文档名匹配。MRR 按第一个相关片段排名计算。计时不含启动及生成。此集用于调参，不代表独立测试效果。",
            "",
            "|模式|Hit@5|Recall@5|MRR|P50 ms|P95 ms|误命中率|",
            "|---|---|---|---|---|---|---|",
        ]
        details = []
        for mode in ["vector", "bm25", "hybrid"]:
            times = []
            fp = []
            hits = []
            for c in cases:
                r = search(Search(query=c["query"], retrieval_mode=mode))
                times.append(r["timing_ms"]["total"])
                names = [x["document"] for x in r["chunks"][:5]]
                gold = set(c["expected"])
                found = gold.intersection(names)
                if gold:
                    hits.append(
                        [
                            bool(found),
                            len(found) / len(gold),
                            max([1 / (1 + names.index(n)) for n in found] or [0]),
                        ]
                    )
                else:
                    fp.append(bool(names))
                if found != gold or not gold and names:
                    details.append(
                        f"- {mode} · {c['query']} · 召回 {', '.join(dict.fromkeys(names)) or '空'}"
                    )
            lines.append(
                "|"
                + mode
                + "|"
                + "|".join(
                    f"{v:.3f}"
                    for v in [*np.mean(hits, axis=0), *np.percentile(times, [50, 95]), np.mean(fp)]
                )
                + "|"
            )
        Path("docs/RAG_EVALUATION.md").write_text(
            "\n".join(lines + ["", "## 未完整召回或误命中的问题", ""] + details) + "\n", "utf8"
        )
    finally:
        manager.close()


if __name__ == "__main__":
    evaluate()
