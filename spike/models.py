"""埋め込みモデルのアダプタ。encode_queries / encode_docs は L2 正規化済み ndarray を返す。

デバイスは環境変数 SPIKE_DEVICE で切り替える（既定 cuda）。vLLM が VRAM を占有している間は
SPIKE_DEVICE=cpu で埋め込み・再ランクを CPU に逃がせる。
"""
from __future__ import annotations

import os

import numpy as np

DEVICE = os.environ.get("SPIKE_DEVICE", "cuda")

MODELS = {
    "ruri": "cl-nagoya/ruri-v3-310m",
    "bge": "BAAI/bge-m3",
    "qwen06": "Qwen/Qwen3-Embedding-0.6B",
    "qwen4": "Qwen/Qwen3-Embedding-4B",
    "qwen8": "Qwen/Qwen3-Embedding-8B",
    "plamo": "pfnet/plamo-embedding-1b",
    "e5inst": "intfloat/multilingual-e5-large-instruct",
    "arctic": "Snowflake/snowflake-arctic-embed-l-v2.0",
    "glucose": "pkshatech/GLuCoSE-base-ja-v2",
}


def _norm(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    return x / np.clip(np.linalg.norm(x, axis=1, keepdims=True), 1e-12, None)


class STEmbedder:
    """sentence-transformers 系（ruri / qwen06 / qwen8）"""

    def __init__(self, key: str):
        import torch
        from sentence_transformers import SentenceTransformer

        name = MODELS[key]
        kwargs = {}
        self.query_prompt = None
        self.doc_prompt = None
        self.query_prompt_name = None
        self.batch = 64
        if key == "ruri":
            self.query_prompt = "検索クエリ: "
            self.doc_prompt = "検索文書: "
        elif key in {"qwen06", "qwen4", "qwen8"}:
            # Qwen3-Embedding は ST 設定に prompts["query"] を同梱
            self.query_prompt_name = "query"
            kwargs["model_kwargs"] = {"torch_dtype": torch.float16}
            kwargs["tokenizer_kwargs"] = {"padding_side": "left"}
            if key in {"qwen4", "qwen8"}:
                self.batch = 4
        elif key == "e5inst":
            # モデルカード指定: クエリはInstructテンプレート、文書はプレフィックスなし
            self.query_prompt = ("Instruct: Given a web search query, retrieve relevant "
                                 "passages that answer the query\nQuery: ")
        elif key == "arctic":
            # ST設定に prompts["query"]（"query: "）を同梱。文書はプレフィックスなし
            self.query_prompt_name = "query"
            kwargs["model_kwargs"] = {"torch_dtype": torch.float16}
        elif key == "glucose":
            # モデルカード指定の retrieval 用プレフィックス
            self.query_prompt = "query: "
            self.doc_prompt = "passage: "
        self.model = SentenceTransformer(name, device=DEVICE, **kwargs)

    def _encode_adaptive(self, texts: list[str], batch: int, **kw) -> np.ndarray:
        """OOM時にバッチを半減して再試行（C1の巨大チャンク対策）。"""
        import torch

        try:
            return self.model.encode(texts, batch_size=batch,
                                     show_progress_bar=False, **kw)
        except torch.OutOfMemoryError:
            torch.cuda.empty_cache()
            if batch == 1:
                raise
            half = max(1, batch // 2)
            outs = [self._encode_adaptive(texts[i:i + 256], half, **kw)
                    for i in range(0, len(texts), 256)]
            return np.vstack(outs)

    def encode_queries(self, texts: list[str]) -> np.ndarray:
        kw = {}
        if self.query_prompt_name:
            kw["prompt_name"] = self.query_prompt_name
        elif self.query_prompt:
            kw["prompt"] = self.query_prompt
        return _norm(self._encode_adaptive(texts, self.batch, **kw))

    def encode_docs(self, texts: list[str]) -> np.ndarray:
        kw = {"prompt": self.doc_prompt} if self.doc_prompt else {}
        # 長文が混じる場合は最初からバッチを絞る
        batch = self.batch if max(map(len, texts)) < 4000 else min(self.batch, 4)
        return _norm(self._encode_adaptive(texts, batch, **kw))


class BgeM3Embedder:
    """bge-m3: dense と sparse(lexical weights) を同時に出す。"""

    def __init__(self):
        from FlagEmbedding import BGEM3FlagModel

        self.model = BGEM3FlagModel(MODELS["bge"], use_fp16=(DEVICE != "cpu"), devices=DEVICE)

    def _encode(self, texts: list[str], sparse: bool):
        out = self.model.encode(texts, batch_size=32, max_length=2048,
                                return_dense=True, return_sparse=sparse)
        dense = _norm(out["dense_vecs"])
        lex = out.get("lexical_weights") if sparse else None
        return dense, lex

    def encode_queries(self, texts):
        return self._encode(texts, sparse=False)[0]

    def encode_docs(self, texts):
        return self._encode(texts, sparse=False)[0]

    def encode_queries_sparse(self, texts):
        return self._encode(texts, sparse=True)

    def encode_docs_sparse(self, texts):
        return self._encode(texts, sparse=True)


class PlamoEmbedder:
    def __init__(self):
        import torch
        from transformers import AutoModel, AutoTokenizer

        name = MODELS["plamo"]
        self.tokenizer = AutoTokenizer.from_pretrained(name, trust_remote_code=True)
        self.model = AutoModel.from_pretrained(
            name, trust_remote_code=True, torch_dtype=torch.bfloat16  # fp16はNaNを出す
        ).to(DEVICE).eval()
        # plamoのremote codeはconfig.max_lengthを参照するが、新しいtransformersの
        # PretrainedConfigはこの属性を持たない（生成系パラメータの分離による）。補完する。
        if not hasattr(self.model.config, "max_length"):
            self.model.config.max_length = 4096
        self.torch = torch

    def _encode(self, texts: list[str], is_query: bool) -> np.ndarray:
        outs = []
        fn = self.model.encode_query if is_query else self.model.encode_document
        with self.torch.inference_mode():
            for i in range(0, len(texts), 16):
                emb = fn(texts[i:i + 16], self.tokenizer)
                outs.append(emb.float().cpu().numpy())
        return _norm(np.vstack(outs))

    def encode_queries(self, texts):
        return self._encode(texts, True)

    def encode_docs(self, texts):
        return self._encode(texts, False)


def build_embedder(key: str):
    if key == "bge":
        return BgeM3Embedder()
    if key == "plamo":
        return PlamoEmbedder()
    return STEmbedder(key)


RERANKERS = {
    "ruri_rr": "cl-nagoya/ruri-v3-reranker-310m",
    "bge_rr": "BAAI/bge-reranker-v2-m3",
    "qwen_rr06": "Qwen/Qwen3-Reranker-0.6B",
    "qwen_rr4": "Qwen/Qwen3-Reranker-4B",
    "qwen_rr8": "Qwen/Qwen3-Reranker-8B",
}


class Reranker:
    def __init__(self, key: str):
        from sentence_transformers import CrossEncoder

        self.model = CrossEncoder(RERANKERS[key], device=DEVICE, max_length=1024)

    def score(self, query: str, texts: list[str]) -> np.ndarray:
        return np.asarray(
            self.model.predict([(query, t) for t in texts], show_progress_bar=False),
            dtype=np.float32,
        )


class QwenReranker:
    """Qwen3-Reranker: causal LM の yes/no ロジットで採点する方式（公式手順）。"""

    INSTRUCT = "Given a web search query, retrieve relevant passages that answer the query"

    def __init__(self, key: str):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        name = RERANKERS[key]
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(name, padding_side="left")
        self.model = AutoModelForCausalLM.from_pretrained(
            name, torch_dtype=torch.float16).to(DEVICE).eval()
        self.yes = self.tok.convert_tokens_to_ids("yes")
        self.no = self.tok.convert_tokens_to_ids("no")
        prefix = ('<|im_start|>system\nJudge whether the Document meets the requirements '
                  'based on the Query and the Instruct provided. Note that the answer can '
                  'only be "yes" or "no".<|im_end|>\n<|im_start|>user\n')
        suffix = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
        self.prefix_ids = self.tok.encode(prefix)
        self.suffix_ids = self.tok.encode(suffix)
        self.batch = 8 if key == "qwen_rr06" else 2

    def score(self, query: str, texts: list[str]) -> np.ndarray:
        scores = []
        for i in range(0, len(texts), self.batch):
            batch = texts[i:i + self.batch]
            inputs = []
            for doc in batch:
                body = f"<Instruct>: {self.INSTRUCT}\n<Query>: {query}\n<Document>: {doc}"
                ids = self.tok.encode(body, truncation=True, max_length=1400)
                inputs.append(self.prefix_ids + ids + self.suffix_ids)
            pad = self.tok.pad({"input_ids": inputs}, padding=True, return_tensors="pt").to(DEVICE)
            with self.torch.inference_mode():
                logits = self.model(**pad).logits[:, -1, :]
                pair = self.torch.stack([logits[:, self.no], logits[:, self.yes]], dim=1)
                probs = self.torch.nn.functional.log_softmax(pair.float(), dim=1)[:, 1]
            scores.extend(probs.exp().cpu().numpy().tolist())
        return np.asarray(scores, dtype=np.float32)


def build_reranker(key: str):
    return QwenReranker(key) if key.startswith("qwen_rr") else Reranker(key)
