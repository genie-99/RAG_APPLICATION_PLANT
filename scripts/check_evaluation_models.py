"""Check exact requested model IDs without logging keys or provider error bodies."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys
from time import perf_counter

parser = argparse.ArgumentParser()
parser.add_argument("--project-root", type=Path, required=True)
parser.add_argument("--env-file", type=Path)
parser.add_argument("--output", type=Path, required=True)
parser.add_argument("--chat-models", nargs="+", default=["gpt-6.1-sol", "gpt-5-mini"])
parser.add_argument("--embedding-models", nargs="*", default=["text-embedding-3-small", "text-embedding-3-large"])
parser.add_argument("--list-models", action="store_true")
args = parser.parse_args()
sys.path.insert(0, str(args.project_root.resolve()))
from dotenv import load_dotenv
if args.env_file:
    load_dotenv(args.env_file, override=False)
from src.config import load_environment
from src.vectorstore.store import _embedding_settings
load_environment()
_, url, key = _embedding_settings()
from openai import OpenAI

result = {"requested_chat_models": args.chat_models,
          "chat_checks": [], "embedding_checks": [], "model_listing": None,
          "local_packages": {name: importlib.util.find_spec(name) is not None
                             for name in ("torch", "transformers", "sentence_transformers", "langchain_huggingface")}}
client = OpenAI(api_key=key, base_url=url, timeout=30, max_retries=0)
def failure(error):
    body = getattr(error, "body", None)
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        body = body["error"]
    message = body.get("message", "") if isinstance(body, dict) else ""
    message = str(message).replace(key, "[REDACTED]")[:800]
    return {"type": type(error).__name__, "status_code": getattr(error, "status_code", None),
            "code": getattr(error, "code", None), "param": getattr(error, "param", None),
            "message": message}
def save():
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
if args.list_models:
    try:
        result["model_listing"] = {"status": "ok", "ids": sorted(m.id for m in client.models.list())}
    except Exception as error:
        result["model_listing"] = {"status": "error", **failure(error)}
save()
for model in result["requested_chat_models"]:
    started = perf_counter()
    try:
        reply = client.chat.completions.create(model=model, messages=[{"role": "user", "content": "연결 확인입니다. OK만 답하세요."}])
        row = {"model": model, "status": "ok", "returned_model": reply.model,
               "usage": reply.usage.model_dump() if reply.usage else None}
    except Exception as error:
        row = {"model": model, "status": "error", **failure(error)}
    row["seconds"] = perf_counter() - started
    result["chat_checks"].append(row)
    save()
    print(json.dumps(row, ensure_ascii=False), flush=True)
for model in args.embedding_models:
    started = perf_counter()
    try:
        reply = client.embeddings.create(model=model, input=["식물의 빛과 물주기 조건"])
        row = {"model": model, "status": "ok", "dimension": len(reply.data[0].embedding),
               "returned_model": reply.model, "usage": reply.usage.model_dump()}
    except Exception as error:
        row = {"model": model, "status": "error", **failure(error)}
    row["seconds"] = perf_counter() - started
    result["embedding_checks"].append(row)
    save()
    print(json.dumps(row, ensure_ascii=False), flush=True)
if result["local_packages"]["torch"]:
    import torch
    result["local_device"] = {"cuda_available": torch.cuda.is_available(),
                              "cuda_device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}
save()
