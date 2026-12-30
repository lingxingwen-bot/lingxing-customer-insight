# -*- coding: utf-8 -*-
"""模型 API 客户端：OpenAI 兼容协议（豆包 / DeepSeek / OpenAI / 通义千问 / 自定义）。"""
import json
import socket
import urllib.error
import urllib.request

PROVIDERS = [
    {"id": "doubao", "name": "豆包 · 火山方舟", "base_url": "https://ark.cn-beijing.volces.com/api/v3", "model_hint": "doubao-seed-1-6-250615（填控制台里的模型/接入点 ID）"},
    {"id": "deepseek", "name": "DeepSeek", "base_url": "https://api.deepseek.com/v1", "model_hint": "deepseek-chat"},
    {"id": "openai", "name": "OpenAI (ChatGPT)", "base_url": "https://api.openai.com/v1", "model_hint": "gpt-4o-mini"},
    {"id": "qwen", "name": "通义千问 · 阿里云", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model_hint": "qwen-plus"},
    {"id": "custom", "name": "自定义（OpenAI 兼容）", "base_url": "", "model_hint": "任意 OpenAI 兼容模型"},
    {"id": "mock", "name": "演示模型（Mock，不调用外部 API）", "base_url": "", "model_hint": "mock"},
]


class LLMError(RuntimeError):
    pass


def provider_meta(pid):
    for p in PROVIDERS:
        if p["id"] == pid:
            return p
    return PROVIDERS[0]


def chat(settings, messages, max_tokens=2200, timeout=120):
    """调用 /chat/completions，返回 {content, usage, model}。"""
    pid = settings.get("provider") or "doubao"
    base = (settings.get("base_url") or "").strip().rstrip("/")
    model = (settings.get("model") or "").strip()
    key = (settings.get("api_key") or "").strip()
    if not base or not model:
        raise LLMError("模型未配置：请先在「数据接入与设置」里填写 Base URL 和模型名称")
    if not key:
        raise LLMError("缺少 API Key：请先到「数据接入与设置」里填写")
    url = base + "/chat/completions"
    payload = {
        "model": model,
        "messages": messages,
        "temperature": float(settings.get("temperature", 0.1) or 0.1),
        "max_tokens": max_tokens,
        "stream": False,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        if e.code == 401:
            raise LLMError("API Key 无效或已过期（HTTP 401）")
        if e.code == 404:
            raise LLMError("Base URL 或模型名称不对（HTTP 404）：%s" % body)
        if e.code == 429:
            raise LLMError("模型限流（HTTP 429），请降低并发或稍后再试")
        raise LLMError("模型接口错误 HTTP %s：%s" % (e.code, body))
    except (socket.timeout, TimeoutError):
        raise LLMError("模型接口超时（%ds）" % timeout)
    except urllib.error.URLError as e:
        raise LLMError("连不上模型接口：%s" % getattr(e, "reason", e))
    try:
        data = json.loads(raw)
        content = data["choices"][0]["message"]["content"]
    except Exception:
        raise LLMError("模型返回格式意外：%s" % raw[:200])
    return {"content": content or "", "usage": data.get("usage") or {}, "model": data.get("model") or model}


def test_connection(settings):
    """发一条最小请求验证配置。"""
    import time
    t0 = time.time()
    r = chat(settings, [{"role": "user", "content": "回复「ok」两个字"}], max_tokens=8, timeout=30)
    return {"ok": True, "latency_ms": int((time.time() - t0) * 1000), "reply": (r.get("content") or "")[:60], "model": r.get("model")}
