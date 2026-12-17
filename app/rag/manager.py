import json
import re
import sqlite3
import threading
import uuid
from pathlib import Path

import jieba
from loguru import logger
from qdrant_client import QdrantClient, models

from app.config import config

from .ingestion import FILES, NAMES, Encoder, chunks, digest


def terms(s):
    return [
        w
        for w in jieba.lcut(s.lower())
        if re.search(r"\w", w)
        and w not in "的了在是有和怎么如何什么为什么一个哪些可以进行以及使用请问介绍一下区别"
    ]


class Manager:
    def __init__(self):
        self.lock = threading.RLock()
        self.build_lock = threading.Lock()
        self.states = {}
        self.errors = {}
        self.encoder = None
        self.client = None
        self.building = None

    def start(self):
        if not config.embedding_model:
            config.embedding_model = "BAAI/bge-small-zh-v1.5"
        root = Path(config.qdrant_path)
        root.parent.mkdir(parents=True, exist_ok=True)
        self.states = {}
        self.errors = {}
        self.db = root.parent / "knowledge.db"
        with sqlite3.connect(self.db) as db:
            db.execute("create table if not exists snapshots(k text primary key, state text)")
            self.states = {k: json.loads(s) for k, s in db.execute("select k,state from snapshots")}
        try:
            self.client = QdrantClient(path=str(root), force_disable_check_same_thread=True)
            self.encoder = Encoder()
        except Exception as e:
            logger.exception("向量初始化失败")
            self.failure = str(e)
        for k in FILES:
            self.build(k)

    def close(self):
        if self.client:
            self.client.close()
        self.client = self.encoder = None

    def stats(self, k):
        with self.lock:
            s = self.states.get(k, {})
            ready = bool(
                self.encoder and s.get("collection") and s.get("model") == config.embedding_model
            )
            return dict(
                id=k,
                name=NAMES[k],
                document_count=len(s.get("hashes", {})),
                chunk_count=len(s.get("rows", [])),
                status="ready" if ready else "bm25_only" if s else "failed",
                building=self.building == k,
                error=self.errors.get(k),
                collection=s.get("collection"),
            )

    def build(self, k, force=False):
        with self.build_lock:
            self.building = k
            try:
                if force and self.client and not self.encoder:
                    self.encoder = Encoder()
                self._build(k, force)
                if self.encoder:
                    self.errors.pop(k, None)
                else:
                    self.errors[k] = self.failure
            except Exception as e:
                self.errors[k] = str(e)
                logger.exception("索引失败 {}", k)
            finally:
                self.building = None
            return self.stats(k)

    def _build(self, k, force):
        folder = Path(config.kb_paper_dir if k == "paper" else config.kb_aiops_dir)
        files = {n: (folder / n).read_bytes() for n in FILES[k]}
        hashes = {n: digest(b) for n, b in files.items()}
        old = self.states.get(k, {})
        signature = [config.embedding_model, config.embedding_dimensions, 3]
        previous = old.get("collection")
        if not self.encoder and previous:
            return
        reuse = (
            not force
            and self.encoder
            and previous
            and signature == old.get("signature")
            and self.client.collection_exists(previous)
            and self.client.count(previous).count == len(old["rows"])
        )
        if reuse and old["hashes"] == hashes:
            return
        rows = []
        for n, b in files.items():
            if reuse and old["hashes"].get(n) == hashes:
                rows.extend(x for x in old["rows"] if x["document_name"] == n)
                continue
            parts = list(chunks(k, n, b.decode("utf-8-sig").replace("\r\n", "\n"), self.encoder))
            if not parts:
                raise ValueError(n + " 内容为空")
            for x in parts:
                x["terms"] = terms(n + " " + x["section"] + " " + x["content"])
            rows.extend(parts)
        target = None
        if self.encoder:
            fresh = [
                x
                for x in rows
                if not reuse or old["hashes"].get(x["document_name"]) != hashes[x["document_name"]]
            ]
            vectors = dict(
                zip(
                    [x["chunk_id"] for x in fresh],
                    self.encoder.encode([x["section"][-96:] + "\n" + x["content"] for x in fresh]),
                )
            )
            with self.lock:
                ids = [x["chunk_id"] for x in rows if x["chunk_id"] not in vectors]
                if ids:
                    vectors.update(
                        {
                            p.id: p.vector
                            for p in self.client.retrieve(previous, ids, with_vectors=True)
                        }
                    )
                base = "kb_" + k
                target = (
                    base
                    if not self.client.collection_exists(base)
                    else base + "_" + uuid.uuid4().hex[:10]
                )
                self.client.create_collection(
                    target,
                    vectors_config=models.VectorParams(
                        size=config.embedding_dimensions, distance=models.Distance.COSINE
                    ),
                )
                self.client.upsert(
                    target,
                    [
                        models.PointStruct(
                            id=x["chunk_id"],
                            vector=vectors[x["chunk_id"]],
                            payload={a: b for a, b in x.items() if a != "terms"},
                        )
                        for x in rows
                    ],
                )
        state = dict(
            collection=target,
            rows=rows,
            hashes=hashes,
            signature=signature,
            model=config.embedding_model,
        )
        with self.lock:
            with sqlite3.connect(self.db) as db:
                db.execute(
                    "insert or replace into snapshots values(?,?)",
                    (k, json.dumps(state, ensure_ascii=False)),
                )
            self.states[k] = state
            if previous and previous != target and self.client.collection_exists(previous):
                self.client.delete_collection(previous)


manager = Manager()
