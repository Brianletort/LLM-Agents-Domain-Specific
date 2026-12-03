# Model compatibility

Generation and embeddings are separate.

The course embedder is `lab-hash-v1`, dimension 64, implemented in `knowledge/index.py`. It is a pinned hash so every student retrieves the same short passages offline. It is not a neural embedding model and it is not a claim about search quality. Changing `ATLAS_EMBEDDING_MODEL` is rejected until the index is rebuilt for a new embedder. Do not mix vectors from two embedders in one Qdrant folder.

Live generation uses an OpenAI-compatible `POST /chat/completions` endpoint. Set `ATLAS_MODEL_PROVIDER`, `ATLAS_MODEL_BASE_URL`, `ATLAS_MODEL_ID`, and, when the server requires it, `ATLAS_MODEL_API_KEY`. Native tool calls are preferred. If the server returns a JSON object with `tool` and `arguments`, the adapter validates that tool against the allowlist and allows one repair request. Free-form text is not executed.

`doctor --live` checks reachability, one completion, and whether a tool call came back. It does not switch the lab into fixture mode.

Run `doctor --live` and one access scenario before you treat a model as compatible. Local GPU servers and hosted OpenAI are both valid if they speak this API. This file does not name a model id, because the id belongs in your `.env`.
