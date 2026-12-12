# -*- coding: utf-8 -*-
"""米游签登录客户端设备配置，未启用设备导入或指纹申请。"""

from __future__ import annotations

import random
import re
import threading
import uuid
from typing import Any

from .. import constants as c

PROFILE_PRESET = "preset"
PROFILE_IMPORTED = "imported"

FP_SERVER = "server"
FP_IMPORTED = "imported"
FP_LEGACY = "legacy"
FP_SOURCES = (FP_SERVER, FP_IMPORTED, FP_LEGACY)
# 只有这两种来源算「可信」：旧版本留下的 fp 多半是随机串，会在下次有机会时被换掉
TRUSTED_FP_SOURCES = (FP_SERVER, FP_IMPORTED)

DEFAULT_OS_VERSION = "13"

# 系统版本按机型首发时的版本填写，品牌取 Build.BRAND 的写法（x-rpc-device_name 是 品牌 + 型号）；
# board 是 Build.BOARD（SoC 平台代号），getFp 要求它非空，内容服务器不校验，这里按机型的 SoC 填
DEVICE_PRESETS: tuple[dict[str, str], ...] = (
    {"label": "Xiaomi 14", "brand": "Xiaomi", "model": "23127PN0CC", "os_version": "14", "board": "pineapple"},
    {"label": "Xiaomi 13", "brand": "Xiaomi", "model": "2211133C", "os_version": "13", "board": "kalama"},
    {"label": "Redmi K70", "brand": "Redmi", "model": "2311DRK48C", "os_version": "14", "board": "kalama"},
    {"label": "Redmi K60", "brand": "Redmi", "model": "23013RK75C", "os_version": "13", "board": "cape"},
    {"label": "OnePlus 12", "brand": "OnePlus", "model": "PJD110", "os_version": "14", "board": "pineapple"},
    {"label": "OPPO Find X7", "brand": "OPPO", "model": "PHZ110", "os_version": "14", "board": "mt6989"},
    {"label": "vivo X100", "brand": "vivo", "model": "V2309A", "os_version": "14", "board": "mt6989"},
    {"label": "Samsung Galaxy S23", "brand": "samsung", "model": "SM-S9110", "os_version": "13", "board": "kalama"},
)

_STATE_LOCK = threading.Lock()


def new_device_id() -> str:
    return str(uuid.uuid4())


def find_preset(model: str) -> dict[str, str] | None:
    model = str(model or "").strip().lower()
    if not model:
        return None
    for preset in DEVICE_PRESETS:
        if preset["model"].lower() == model:
            return preset
    return None


def sdk_for(os_version: str) -> int:
    """Android 主版本号换算成 API Level：10-12 差 19，13 起差 20（12L 的 32 单独出现，不在这里处理）。"""
    match = re.match(r"\d+", str(os_version or ""))
    if not match:
        return 0
    major = int(match.group())
    return major + 19 if major <= 12 else major + 20


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _brand_from_name(name: str, model: str) -> str:
    if not name:
        return ""
    if model and name.lower().endswith(model.lower()):
        return name[: len(name) - len(model)].strip()
    return name.split()[0]


# ---------------------------------------------------------------------------
# 档案规整与迁移
# ---------------------------------------------------------------------------


def apply_preset(device: dict[str, Any], preset: dict[str, str]) -> None:
    for key in ("ua", "oaid", "android_id", "ext_fields"):
        device.pop(key, None)
    device.update(
        {
            "source": PROFILE_PRESET,
            "brand": preset["brand"],
            "model": preset["model"],
            "name": f"{preset['brand']} {preset['model']}",
            "os_version": preset["os_version"],
            "sdk": sdk_for(preset["os_version"]),
        }
    )


def normalize_device(config: dict[str, Any]) -> None:
    """补齐并整理 config["device"]。能自洽的信息都在这里补好，调用方只管读。"""
    device = config.get("device")
    if not isinstance(device, dict):
        device = {}
        config["device"] = device
    # 机型预设改为内置，不再写进配置文件
    device.pop("presets", None)
    device["id"] = _text(device.get("id")) or new_device_id()
    with _STATE_LOCK:
        _normalize_profile(device)
        _normalize_fp(device)


def _normalize_profile(device: dict[str, Any]) -> None:
    model = _text(device.get("model"))
    source = device.get("source")
    if source not in (PROFILE_PRESET, PROFILE_IMPORTED):
        # 没有 source 的是旧版配置，或者是全新配置
        if not model:
            apply_preset(device, random.choice(DEVICE_PRESETS))
            return
        preset = find_preset(model)
        if preset:
            # 旧版 name 填的是营销名（Xiaomi 14），请求里应该是 品牌 + 型号，所以整体按预设重写
            apply_preset(device, preset)
            return
        source = PROFILE_IMPORTED
        # 旧版 name 填的是营销名：品牌取它的第一个词，请求里的名字改成 品牌 + 型号
        if not _text(device.get("brand")):
            device["brand"] = _brand_from_name(_text(device.get("name")), model)
        device["name"] = ""
    if not model:
        apply_preset(device, random.choice(DEVICE_PRESETS))
        return
    preset = find_preset(model)
    name = _text(device.get("name"))
    brand = _text(device.get("brand")) or (preset["brand"] if preset else _brand_from_name(name, model))
    os_version = _text(device.get("os_version")) or (preset["os_version"] if preset else DEFAULT_OS_VERSION)
    device["source"] = source
    device["model"] = model
    device["brand"] = brand
    device["name"] = name or f"{brand} {model}".strip()
    device["os_version"] = os_version
    device["sdk"] = sdk_for(os_version)
    for key in ("ua", "oaid", "android_id"):
        if key in device:
            device[key] = _text(device[key])
    if not isinstance(device.get("ext_fields"), dict):
        device.pop("ext_fields", None)


def _normalize_fp(device: dict[str, Any]) -> None:
    fp = _text(device.get("fp"))
    device["fp"] = fp
    if not fp:
        device["fp_source"] = ""
        device["fp_time"] = 0
        return
    if device.get("fp_source") not in FP_SOURCES:
        device["fp_source"] = FP_LEGACY
    try:
        device["fp_time"] = max(int(device.get("fp_time") or 0), 0)
    except (TypeError, ValueError):
        device["fp_time"] = 0


# ---------------------------------------------------------------------------
# 请求里用到的设备字段（容忍 {"id": "dev"} 这类只有部分字段的字典）
# ---------------------------------------------------------------------------


def device_model(device: dict[str, Any]) -> str:
    return _text(device.get("model")) or DEVICE_PRESETS[0]["model"]


def device_name(device: dict[str, Any]) -> str:
    name = _text(device.get("name"))
    if name:
        return name
    brand = _text(device.get("brand")) or DEVICE_PRESETS[0]["brand"]
    return f"{brand} {device_model(device)}"


def sys_version(device: dict[str, Any]) -> str:
    return _text(device.get("os_version")) or DEFAULT_OS_VERSION


def effective_fp(device: dict[str, Any]) -> str:
    """请求里该带的 device_fp。没有就是空串，调用方据此省略 x-rpc-device_fp。"""
    return _text(device.get("fp"))


def has_trusted_fp(device: dict[str, Any]) -> bool:
    return bool(effective_fp(device)) and device.get("fp_source") in TRUSTED_FP_SOURCES


def is_app_ua(ua: str) -> bool:
    return 0 < len(ua) <= 512 and "Mozilla/5.0" in ua and "miHoYoBBS" in ua


def mobile_ua(device: dict[str, Any]) -> str:
    """App 内 WebView 的 UA。导入的真机 UA 优先，否则按档案里的系统版本和型号拼。"""
    imported = _text(device.get("ua"))
    if is_app_ua(imported):
        return imported
    return (
        f"Mozilla/5.0 (Linux; Android {sys_version(device)}; {device_model(device)}) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 "
        f"Chrome/{c.WEBVIEW_CHROME_VERSION} Mobile Safari/537.36 miHoYoBBS/{c.BBS_VERSION}"
    )
