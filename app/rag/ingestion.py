import hashlib
import re
import subprocess
import uuid
from pathlib import Path

import numpy as np

from app.config import config

FILES = {
    "paper": [
        "1-BNRM_精读.md",
        "2-Inference-Time_Reward_Hacking_精读.md",
        "4-Reward_Under_Attack_精读.md",
        "5-NormBT_精读.md",
        "8-GenPRM_精读.md",
    ],
    "aiops": [
        "cpu_high_usage.md",
        "disk_high_usage.md",
        "memory_high_usage.md",
        "service_unavailable.md",
        "slow_response.md",
    ],
}
NAMES = {"paper": "RLHF 与奖励模型论文知识库", "aiops": "AIOps 智能运维知识库"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def asset(name, expected):
    p = Path("data/models/bge") / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists() and digest(p.read_bytes()) == expected:
        return p
    tmp = p.with_suffix(".part")
    url = (
        "https://modelscope.cn/models/Xenova/bge-small-zh-v1.5/resolve/master/"
        + ("onnx/" if name.endswith("onnx") else "")
        + name
    )
    for args in [[], ["--proxy", "http://127.0.0.1:7897"]]:
        if (
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--connect-timeout",
                    "10",
                    "--max-time",
                    "180",
                    *args,
                    url,
                    "-o",
                    str(tmp),
                ]
            ).returncode
            == 0
            and digest(tmp.read_bytes()) == expected
        ):
            tmp.replace(p)
            return p
    raise RuntimeError(name + " 下载或校验失败")


class Encoder:
    def __init__(self):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        if config.embedding_model != "BAAI/bge-small-zh-v1.5" or config.embedding_device != "cpu":
            raise ValueError("仅支持本地 BGE-small-zh-v1.5 CPU")
        self.tokenizer = Tokenizer.from_file(
            str(
                asset(
                    "tokenizer.json",
                    "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
                )
            )
        )
        self.tokenizer.no_truncation()
        self.tokenizer.enable_padding()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        self.session = ort.InferenceSession(
            str(
                asset(
                    "model.onnx", "69a0b846f4f116b5e6aabf9546ea6754d02264f3211a13a1bd69b31b8040749a"
                )
            ),
            opts,
            providers=["CPUExecutionProvider"],
        )
        self.encode(["测试"])

    def fits(self, s):
        return len(self.tokenizer.encode(s.lower()).ids) <= 512

    def encode(self, texts):
        out = []
        batch = config.embedding_batch_size
        for i in range(0, len(texts), batch):
            tokens = self.tokenizer.encode_batch([t.lower() for t in texts[i : i + batch]])
            if len(tokens[0].ids) > 512:
                raise ValueError("输入超过 512 tokens")
            data = {
                k: np.asarray([getattr(t, v) for t in tokens], dtype=np.int64)
                for k, v in [
                    ("input_ids", "ids"),
                    ("attention_mask", "attention_mask"),
                    ("token_type_ids", "type_ids"),
                ]
            }
            x = self.session.run(None, {i.name: data[i.name] for i in self.session.get_inputs()})[
                0
            ][:, 0]
            if x.shape[1] != config.embedding_dimensions:
                raise ValueError("Embedding 维度不匹配")
            out.extend((x / np.linalg.norm(x, axis=1, keepdims=True)).tolist())
        return out


def split(text, size, overlap, fits):
    # Keep fenced blocks, display math and consecutive table rows together.
    blocks = re.findall(
        r"(?ms)^" + r"(\x60{3}.*?^\x60{3}[^\n]*|\$\$.*?\$\$|(?:\|[^\n]*\n)+|[^\n]+)", text + "\n"
    )
    headings = {}
    buf = ""
    section = ""
    for block in blocks + ["# EOF"]:
        h = re.match(r"^(#{1,6})\s+(.+)", block)
        if h:
            if buf.strip():
                yield section, buf.strip()
            level = len(h[1])
            headings = {k: v for k, v in headings.items() if k < level}
            headings[level] = h[2]
            section = " > ".join(headings.values())
            buf = ""
            continue
        if buf and (len(buf) + len(block) > size or not fits(section[-96:] + "\n" + buf + block)):
            yield section, buf.strip()
            buf = (
                buf[-overlap:]
                if len(buf) > overlap
                and len(block) < size - overlap
                and fits(section[-96:] + "\n" + buf[-overlap:] + block)
                else ""
            )
        buf += block + "\n"
        while not fits(section[-96:] + "\n" + buf.strip()):
            n = min(size, len(buf) - 1)
            while n > 1 and not fits(section[-96:] + "\n" + buf[:n]):
                n = max(1, n * 3 // 4)
            yield section, buf[:n]
            buf = buf[n - min(overlap, n // 3) :]


def chunks(k, name, text, encoder):
    doc = k + "_" + name.split("_精读")[0].removesuffix(".md")
    for i, (section, content) in enumerate(
        split(
            text,
            *((800, 120) if k == "paper" else (500, 80)),
            encoder.fits if encoder else lambda s: len(s) <= 512,
        )
    ):
        yield dict(
            kb_id=k,
            document_name=name,
            document_id=doc,
            chunk_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{doc}/{i}")),
            chunk_index=i,
            section=section,
            title=section.split(" > ")[0] or name,
            content=content,
            content_hash=digest(content.encode()),
            embedding_model=config.embedding_model,
        )
