import os
import json
import logging
from typing import Optional, List, Dict, Any

logger = logging.getLogger("okghumo.llm")

# Provider configs: (name, base_url, api_key_env, default_model)
PROVIDERS = [
    ("openai", "https://api.openai.com/v1", "OPENAI_API_KEY", "gpt-4o-mini"),
    ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY", "gemini-1.5-flash"),
    ("nvidia", "https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY", "meta/llama-3.1-8b-instruct"),
    ("ollama", "http://localhost:11434/v1", None, "llama3.2:latest"),
]


def _available_providers():
    out = []
    for name, base, key_env, model in PROVIDERS:
        if key_env is None:
            # ollama: check if reachable
            out.append((name, base, "ollama", model))
            continue
        key = os.getenv(key_env)
        if key:
            out.append((name, base, key, model))
    return out


def get_provider_chain():
    return _available_providers()


def chat_completion(messages: List[Dict[str, str]], model: Optional[str] = None,
                   temperature: float = 0.3, max_tokens: int = 1024,
                   tools: Optional[List[Dict]] = None) -> Dict[str, Any]:
    """Try providers in order; return {provider, model, content, tool_calls, raw}."""
    from openai import OpenAI
    last_err = None
    for name, base, key, default_model in get_provider_chain():
        m = model or os.getenv(f"{name.upper()}_MODEL") or default_model
        try:
            client = OpenAI(api_key=key, base_url=base, timeout=30.0)
            kwargs = dict(model=m, messages=messages, temperature=temperature, max_tokens=max_tokens)
            if tools:
                kwargs["tools"] = tools
                kwargs["tool_choice"] = "auto"
            resp = client.chat.completions.create(**kwargs)
            choice = resp.choices[0].message
            tool_calls = []
            if getattr(choice, "tool_calls", None):
                for tc in choice.tool_calls:
                    try:
                        args = json.loads(tc.function.arguments or "{}")
                    except Exception:
                        args = {}
                    tool_calls.append({"id": tc.id, "name": tc.function.name, "arguments": args})
            return {
                "provider": name,
                "model": m,
                "content": choice.content or "",
                "tool_calls": tool_calls,
                "finish_reason": resp.choices[0].finish_reason,
            }
        except Exception as e:
            logger.warning("provider %s failed: %s", name, e)
            last_err = e
            continue
    raise RuntimeError(f"All LLM providers failed: {last_err}")


def embed_text(text: str) -> List[float]:
    """Embed using available provider; Ollama nomic-embed-text by default."""
    from openai import OpenAI
    # prefer openai, then gemini, then ollama
    chain = get_provider_chain()
    # move ollama last for embeddings? nomic-embed-text is good; try ollama first if no openai
    for name, base, key, default_model in chain:
        model = None
        if name == "openai":
            model = "text-embedding-3-small"
        elif name == "gemini":
            model = "text-embedding-004"
        elif name == "ollama":
            model = "nomic-embed-text:latest"
        else:
            continue
        try:
            client = OpenAI(api_key=key, base_url=base, timeout=30.0)
            resp = client.embeddings.create(model=model, input=text)
            return resp.data[0].embedding
        except Exception as e:
            logger.warning("embed via %s failed: %s", name, e)
            continue
    # fallback: hash-based pseudo embedding
    import hashlib
    h = hashlib.sha256(text.encode()).digest()
    return [ (b / 255.0) for b in h ] + [0.0] * (384 - 32)


def is_available() -> bool:
    return len(get_provider_chain()) > 0
