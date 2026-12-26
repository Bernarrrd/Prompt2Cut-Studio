import os
import re
from typing import Tuple
import httpx

SYSTEM_PROMPT = """You are an industrial CNC & laser-cutting vector graphic prompt engineer.
Convert the user's casual idea into a concise, high-precision English prompt for an image generation model (FLUX / Z-Image / Qwen-Image).

STRICT MANUFACTURING RULES:
1. Pure solid flat black ink (#000000) on pure solid white background (#FFFFFF) ONLY.
2. Bold, clean, closed vector silhouette shapes and strong iconic contours suitable for laser engraving and die-cut badges.
3. ZERO gradients, ZERO gray shading, ZERO halftones, ZERO photorealistic lighting, ZERO 3D shadows, ZERO background clutter, ZERO thin messy sketch lines.
4. Centered single emblem composition with generous white margin around all edges.
5. STRICTLY NO text, NO letters, NO numbers, NO typography, NO brand initials, and NO watermarks unless the user explicitly requests specific wording. Pure iconic graphic shapes ONLY.
6. Output ONLY the final English prompt text, no explanations, no markdown, no quotes."""

STYLE_SUFFIXES = {
    "cyber_badge": "cyberpunk geometric mecha emblem, sharp symmetrical angular cuts, bold stencil silhouette, laser cut ready",
    "minimal_line": "minimalist Scandinavian mono-weight emblem, clean geometric shapes, bold negative space, flat black vector stamp",
    "retro_stamp": "vintage outdoor woodcut badge style, thick bold black strokes, clean symmetrical crest, flat high-contrast linocut",
    "origami": "low-poly origami faceted animal silhouette, sharp crisp polygonal cutouts, bold black ink shapes on pure white",
}

KEYWORD_MAP = {
    "狼": "cybernetic wolf head emblem",
    "机械": "mechanical armored",
    "赛博": "cyberpunk futuristic",
    "猫": "geometric origami cat head emblem",
    "狐": "sleek geometric fox head emblem",
    "龙": "traditional stylized dragon crest",
    "山": "alpine mountain peaks and pine trees outdoor badge",
    "露营": "camping wilderness circular emblem with mountains and moon",
    "徽章": "tactical shield badge",
    "骷髅": "geometric sugar skull stencil emblem",
    "火箭": "retro sci-fi rocket launch patch emblem",
    "咖啡": "minimalist coffee cup and bean crest",
}


def _fallback_enhance(user_prompt: str, style: str) -> str:
    """无 DeepSeek Key 时的离线工程提示词转译器"""
    matched_concepts = [eng for cn, eng in KEYWORD_MAP.items() if cn in user_prompt]
    # 如果用户输入本身含英文词，也保留下来
    ascii_words = re.findall(r"[A-Za-z0-9\-]+", user_prompt)
    parts = matched_concepts + ascii_words
    subject = ", ".join(dict.fromkeys(parts)) if parts else "symmetrical geometric maker emblem"

    style_desc = STYLE_SUFFIXES.get(style, STYLE_SUFFIXES["cyber_badge"])
    return (
        f"Flat 2D vector icon of {subject}, {style_desc}, "
        f"pure solid black ink on pure white background, extreme high contrast, "
        f"clean closed bold shapes, no gray, no gradients, no shading, no shadows, "
        f"centered emblem with wide white border, laser engraving stencil style."
    )


async def enhance_prompt(user_prompt: str, style: str = "cyber_badge") -> Tuple[str, str]:
    """
    将大白话转译为激光雕刻工程生图 Prompt。
    返回: (enhanced_prompt, provider_name)
    """
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        return _fallback_enhance(user_prompt, style), "local-rule-engine"

    base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
    style_hint = STYLE_SUFFIXES.get(style, STYLE_SUFFIXES["cyber_badge"])

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"User idea: {user_prompt}\nTarget aesthetic: {style_hint}",
            },
        ],
        "temperature": 0.4,
        "max_tokens": 220,
    }

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            enhanced = data["choices"][0]["message"]["content"].strip().strip('"')
            if enhanced:
                return enhanced, f"deepseek ({model})"
    except Exception as e:
        print(f"[llm_helper] DeepSeek 调用失败，已自动降级到本地引擎: {e}")

    return _fallback_enhance(user_prompt, style), "local-rule-engine (fallback)"