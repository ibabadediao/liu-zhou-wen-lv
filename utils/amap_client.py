"""
高德 Web 服务(restapi.amap.com)公共客户端

- 统一从环境变量读取密钥, 未设置时回退 config/agent.yml
- 支持数字签名校验: 参数按 key 名升序拼接, 末尾拼私钥取 md5 作为 sig
- 个人/企业 key 有 QPS 限制, 命中限流码时短暂退避重试, 其余错误直接抛出
"""
import hashlib
import os
import time

import requests

from utils.config_handler import agent_config

AMAP_BASE = "https://restapi.amap.com"

# 限流类错误码: 短时间内请求过多(秒级) / 并发超限, 退避后可恢复
_QPS_CODES = {"10004", "10019", "10020", "10021"}


def amap_credentials() -> tuple[str, str]:
    """返回 (Web 服务 key, 数字签名私钥), 优先环境变量"""
    api_key = os.getenv("AMAP_API_KEY") or agent_config.get("amap_api_key", "")
    private_key = os.getenv("AMAP_PRIVATE_KEY") or agent_config.get("amap_private_key", "")
    return api_key or "", private_key or ""


def amap_configured() -> bool:
    """是否配置了可用的高德 Web 服务 key"""
    return bool(amap_credentials()[0])


def amap_request(path: str, params: dict, *, timeout: int = 10, retries: int = 2) -> dict:
    """
    调用高德 Web 服务接口并返回 JSON
    :raises RuntimeError: 未配置密钥或接口返回异常
    """
    api_key, private_key = amap_credentials()
    if not api_key:
        raise RuntimeError("未配置高德 API Key")

    query = dict(params)
    query["key"] = api_key
    raw = "&".join(f"{k}={v}" for k, v in sorted(query.items())) + private_key
    query["sig"] = hashlib.md5(raw.encode("utf-8")).hexdigest()

    resp = {}
    for attempt in range(retries + 1):
        r = requests.get(f"{AMAP_BASE}{path}", params=query, timeout=timeout)
        resp = r.json()
        if resp.get("status") == "1":
            return resp
        # 秒级限流: 等一会再试, 其余错误不重试直接抛
        if str(resp.get("infocode", "")) in _QPS_CODES and attempt < retries:
            time.sleep(0.5 * (attempt + 1))
            continue
        break
    raise RuntimeError(f"高德接口返回异常: {resp.get('info')}")


def amap_request_bytes(path: str, params: dict, *, timeout: int = 15) -> bytes:
    """
    调用高德返回图片等二进制的接口(如 /v3/staticmap), 返回响应字节
    非图片响应视为错误并解析其中的高德错误信息
    """
    api_key, private_key = amap_credentials()
    if not api_key:
        raise RuntimeError("未配置高德 API Key")

    query = dict(params)
    query["key"] = api_key
    raw = "&".join(f"{k}={v}" for k, v in sorted(query.items())) + private_key
    query["sig"] = hashlib.md5(raw.encode("utf-8")).hexdigest()

    for attempt in range(3):
        r = requests.get(f"{AMAP_BASE}{path}", params=query, timeout=timeout)
        ctype = r.headers.get("content-type", "")
        if "image" in ctype:
            return r.content
        try:
            resp = r.json()
        except Exception:
            raise RuntimeError(f"高德接口返回异常: {ctype}")
        if str(resp.get("infocode", "")) in _QPS_CODES and attempt < 2:
            time.sleep(0.5 * (attempt + 1))
            continue
        raise RuntimeError(f"高德接口返回异常: {resp.get('info')}")
    raise RuntimeError("高德接口返回异常: 请求过于频繁")
