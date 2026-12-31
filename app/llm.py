# -*- coding: utf-8 -*-
"""模型 API 客户端：OpenAI 兼容协议（豆包 / DeepSeek / OpenAI / 通义千问 / 自定义）。"""
import json
import socket
import time
import urllib.error
import urllib.request

PROVIDERS = [
    {
        "id": "doubao", "name": "豆包 · 火山方舟",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model_hint": "doubao-seed-1-6-250615（填控制台里的模型/接入点 ID）",
        "default_model": "doubao-seed-1-6-250615",
        "models": [
            "doubao-seed-1-6-250615",
            "doubao-seed-1-6-thinking-250715",
            "doubao-seed-1-6-flash-250828",
            "doubao-1-5-pro-32k-250115",
            "doubao-1-5-lite-32k-250115",
        ],
    },
    {
        "id": "deepseek", "name": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1", "model_hint": "deepseek-chat",
        "default_model": "deepseek-chat",
        "models": ["deepseek-chat", "deepseek-reasoner"],
    },
    {
        "id": "openai", "name": "OpenAI (ChatGPT)",
        "base_url": "https://api.openai.com/v1", "model_hint": "gpt-4o-mini",
        "default_model": "gpt-4o-mini",
        "models": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1", "o4-mini"],
    },
    {
        "id": "qwen", "name": "通义千问 · 阿里云",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model_hint": "qwen-plus",
        "default_model": "qwen-plus",
        "models": ["qwen-plus", "qwen-max", "qwen-turbo", "qwen-long"],
    },
    {
        "id": "custom", "name": "自定义（OpenAI 兼容）", "base_url": "",
        "model_hint": "任意 OpenAI 兼容模型", "default_model": "", "models": [],
    },
    {
        "id": "mock", "name": "演示模型（Mock，不调用外部 API）", "base_url": "",
        "model_hint": "mock", "default_model": "mock", "models": ["mock"],
    },
]

# 从服务商 /models 接口同步时过滤掉非对话模型，避免下拉列表被向量 / 语音 / 图像模型淹没
_NON_CHAT_MODEL_HINTS = (
    "embed", "tts", "whisper", "transcribe", "speech", "realtime", "audio",
    "dall-e", "moderation", "sora", "video", "rerank", "bge-", "-image",
)


class LLMError(RuntimeError):
    pass


def provider_meta(pid):
    for p in PROVIDERS:
        if p["id"] == pid:
            return p
    return PROVIDERS[0]


def chat(settings, messages, max_tokens=8192, timeout=120):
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
    temp_raw = settings.get("temperature")
    if temp_raw in (None, ""):
        temp_raw = 0.1
    try:
        temperature = max(0.0, min(1.0, float(temp_raw)))
    except Exception:
        temperature = 0.1
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        method="POST",
    )
    raw = None
    last_err = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
            break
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
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                last_err = "模型接口限流/繁忙（HTTP %s）" % e.code
                time.sleep(1.5 * (attempt + 1))
                continue
            if e.code == 429:
                raise LLMError("模型限流（HTTP 429），请降低并发或稍后再试")
            raise LLMError("模型接口错误 HTTP %s：%s" % (e.code, body))
        except (socket.timeout, TimeoutError):
            if attempt < 2:
                last_err = "模型接口超时（%ds）" % timeout
                time.sleep(1.0 * (attempt + 1))
                continue
            raise LLMError("模型接口超时（%ds）" % timeout)
        except urllib.error.URLError as e:
            reason = getattr(e, "reason", e)
            if attempt < 2:
                last_err = "连不上模型接口：%s" % reason
                time.sleep(1.0 * (attempt + 1))
                continue
            raise LLMError("连不上模型接口：%s" % reason)
    if raw is None:
        raise LLMError(last_err or "模型接口请求失败")
    try:
        data = json.loads(raw)
        content = data["choices"][0]["message"]["content"]
    except Exception:
        raise LLMError("模型返回格式意外：%s" % raw[:200])
    return {"content": content or "", "usage": data.get("usage") or {}, "model": data.get("model") or model}


def list_models(base_url, api_key, timeout=12):
    """向 OpenAI 兼容服务商的 GET /models 拉取模型 ID；过滤明显非对话模型。"""
    base = (base_url or "").strip().rstrip("/")
    key = (api_key or "").strip()
    if not base:
        raise LLMError("请先填写 Base URL")
    if not key:
        raise LLMError("请先填写 API Key 再同步模型列表")
    req = urllib.request.Request(
        base + "/models",
        headers={"Authorization": "Bearer " + key, "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise LLMError("API Key 无效或已过期（HTTP 401）")
        if e.code == 404:
            raise LLMError("服务商不支持模型列表接口或 Base URL 不对（HTTP 404），可改用自定义输入")
        raise LLMError("获取模型列表失败（HTTP %s）" % e.code)
    except (socket.timeout, TimeoutError):
        raise LLMError("获取模型列表超时（%ds）" % timeout)
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", e)
        raise LLMError("连不上模型接口：%s" % reason)
    try:
        data = json.loads(raw)
    except Exception:
        raise LLMError("服务商返回的模型列表不是有效 JSON")
    entries = data.get("data") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        entries = data.get("models") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise LLMError("服务商没有返回可用模型列表")
    raw_ids = []
    for item in entries:
        if isinstance(item, str):
            mid = item.strip()
        elif isinstance(item, dict):
            mid = str(item.get("id") or item.get("name") or item.get("model") or "").strip()
        else:
            mid = ""
        if mid and mid not in raw_ids:
            raw_ids.append(mid)
    if not raw_ids:
        raise LLMError("服务商返回的模型列表为空")
    chat_ids = [m for m in raw_ids if not any(h in m.lower() for h in _NON_CHAT_MODEL_HINTS)]
    return (chat_ids or raw_ids)[:80]


def test_connection(settings):
    """发一条最小请求验证配置。"""
    import time
    t0 = time.time()
    r = chat(settings, [{"role": "user", "content": "回复「ok」两个字"}], max_tokens=8, timeout=30)
    return {"ok": True, "latency_ms": int((time.time() - t0) * 1000), "reply": (r.get("content") or "")[:60], "model": r.get("model")}
