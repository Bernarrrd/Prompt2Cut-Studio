import base64
import hashlib
import io
import math
import os
from typing import List, Tuple

import httpx
from PIL import Image, ImageDraw

CANVAS = 1024
CX = CANVAS // 2
CY = CANVAS // 2


def _mirror(pts: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """沿画布中轴线 x=CX 水平镜像"""
    return [(CANVAS - x, y) for x, y in pts]


def _draw_sym_poly(draw: ImageDraw.ImageDraw, pts: List[Tuple[float, float]], fill: int):
    """绘制左右完全对称的多边形"""
    draw.polygon(pts, fill=fill)
    draw.polygon(_mirror(pts), fill=fill)


def _draw_cyber_wolf(draw: ImageDraw.ImageDraw):
    """高精度赛博朋克机械狼头徽章（带多层镂空与装甲分件）"""
    # 1. 外围战术六边形切角装甲框
    outer_hex = [
        (512, 92), (860, 270), (860, 675), (512, 925), (164, 675), (164, 270)
    ]
    inner_hex = [
        (512, 140), (816, 295), (816, 650), (512, 872), (208, 650), (208, 295)
    ]
    draw.polygon(outer_hex, fill=0)
    draw.polygon(inner_hex, fill=255)

    # 装甲边框赛博切口（模拟工业机械断层）
    _draw_sym_poly(draw, [(145, 440), (235, 440), (235, 472), (145, 472)], fill=255)
    _draw_sym_poly(draw, [(265, 165), (320, 138), (342, 185), (288, 212)], fill=255)

    # 2. 狼头主体剪影（左右对称拼合）
    # 尖耳 + 颅骨外轮廓
    half_head = [
        (512, 230),
        (430, 260),
        (335, 165),  # 耳尖
        (315, 330),
        (250, 410),  # 颊部装甲
        (285, 515),
        (262, 570),  # 侧鬃刺
        (352, 650),
        (405, 765),  # 下颌折角
        (465, 818),
        (512, 835),
    ]
    _draw_sym_poly(draw, half_head, fill=0)

    # 3. 内部机械镂空细节（白色抠图 -> 矢量化后形成精准镂空雕刻）
    # 耳内三角镂空
    _draw_sym_poly(draw, [(350, 222), (402, 288), (344, 335)], fill=255)

    # 额头核心菱形能量槽
    forehead = [(512, 275), (552, 345), (512, 425), (472, 345)]
    draw.polygon(forehead, fill=255)
    # 能量槽内部黑核（测试多层嵌套 evenodd 渲染）
    forehead_core = [(512, 318), (528, 345), (512, 380), (496, 345)]
    draw.polygon(forehead_core, fill=0)

    # 眉弓机械缝隙
    _draw_sym_poly(draw, [(450, 365), (345, 395), (322, 435), (442, 405)], fill=255)

    # 锐利发光机械眼（白底镂空 + 内部黑瞳）
    _draw_sym_poly(draw, [(355, 462), (455, 492), (432, 535), (345, 502)], fill=255)
    _draw_sym_poly(draw, [(395, 486), (426, 496), (416, 516), (388, 504)], fill=0)

    # 颊部散热格栅（三条平行机械槽）
    for dy in (0, 38, 76):
        _draw_sym_poly(
            draw,
            [(292 + dy * 0.25, 530 + dy), (370 + dy * 0.15, 565 + dy),
             (362 + dy * 0.15, 586 + dy), (284 + dy * 0.25, 551 + dy)],
            fill=255,
        )

    # 鼻梁装甲分缝
    _draw_sym_poly(draw, [(476, 445), (496, 445), (484, 625), (458, 610)], fill=255)

    # 鼻头镂空与机械吻部
    nose_cut = [(512, 625), (566, 650), (546, 702), (512, 720), (478, 702), (458, 650)]
    draw.polygon(nose_cut, fill=255)
    nose_core = [(512, 646), (542, 662), (512, 696), (482, 662)]
    draw.polygon(nose_core, fill=0)

    # 机械獠牙/下颌分割线
    _draw_sym_poly(draw, [(420, 718), (472, 745), (452, 780), (412, 748)], fill=255)

    # 顶部赛博电路点缀
    draw.ellipse((498, 165, 526, 193), fill=0)
    _draw_sym_poly(draw, [(430, 178), (475, 178), (475, 192), (430, 192)], fill=0)


def _draw_mountain_badge(draw: ImageDraw.ImageDraw):
    """复古户外露营山脉徽章"""
    # 双层粗圆环
    draw.ellipse((112, 112, 912, 912), fill=0)
    draw.ellipse((162, 162, 862, 862), fill=255)
    draw.ellipse((190, 190, 834, 834), fill=0)
    draw.ellipse((214, 214, 810, 810), fill=255)

    # 太阳 + 辐射光线
    draw.ellipse((438, 250, 586, 398), fill=0)
    draw.ellipse((468, 280, 556, 368), fill=255)
    draw.ellipse((492, 304, 532, 344), fill=0)

    # 主峰与侧峰（实心黑山体）
    draw.polygon([(220, 610), (415, 370), (565, 610)], fill=0)
    draw.polygon([(450, 610), (630, 340), (805, 610)], fill=0)

    # 山体雪顶镂空（白色锯齿）
    draw.polygon([(415, 405), (365, 470), (402, 455), (425, 480), (465, 455)], fill=255)
    draw.polygon([(630, 376), (575, 455), (618, 438), (645, 468), (685, 442)], fill=255)

    # 前景三棵剪影松树
    for tx, ty, scale in [(335, 625, 1.0), (512, 635, 1.2), (690, 625, 0.95)]:
        for layer in range(3):
            y_top = ty - int((115 - layer * 28) * scale)
            y_bot = ty - int((50 - layer * 26) * scale)
            half_w = int((26 + layer * 14) * scale)
            draw.polygon([(tx, y_top), (tx - half_w, y_bot), (tx + half_w, y_bot)], fill=0)
        draw.rectangle((tx - 9, ty - 2, tx + 9, ty + 28), fill=0)

    # 底部湖面波纹条
    for i, w in enumerate([480, 390, 260]):
        y = 665 + i * 44
        draw.rounded_rectangle((CX - w // 2, y, CX + w // 2, y + 22), radius=11, fill=0)


def _draw_origami_cat(draw: ImageDraw.ImageDraw):
    """低多边形几何折纸猫徽章"""
    # 圆形外框
    draw.ellipse((124, 124, 900, 900), fill=0)
    draw.ellipse((172, 172, 852, 852), fill=255)

    # 对称猫头多边形
    half_cat = [
        (512, 310),
        (415, 315),
        (300, 210),  # 尖耳
        (268, 420),
        (245, 555),  # 脸颊
        (335, 705),
        (450, 780),
        (512, 795),
    ]
    _draw_sym_poly(draw, half_cat, fill=0)

    # 耳内镂空
    _draw_sym_poly(draw, [(318, 268), (382, 336), (305, 405)], fill=255)
    # 额头几何花纹
    draw.polygon([(512, 355), (540, 420), (512, 465), (484, 420)], fill=255)
    # 杏仁猫眼 + 竖瞳
    _draw_sym_poly(draw, [(325, 495), (442, 515), (422, 565), (342, 548)], fill=255)
    _draw_sym_poly(draw, [(380, 505), (398, 508), (392, 554), (376, 550)], fill=0)
    # 鼻子与嘴部折纸分割
    draw.polygon([(512, 622), (552, 646), (512, 682), (472, 646)], fill=255)
    _draw_sym_poly(draw, [(492, 695), (512, 682), (512, 702), (445, 745), (432, 725)], fill=255)
    # 胡须切口
    for dy in (0, 42):
        _draw_sym_poly(draw, [(240, 580 + dy), (345, 598 + dy), (340, 616 + dy), (235, 598 + dy)], fill=255)


def _draw_procedural_crest(draw: ImageDraw.ImageDraw, seed_text: str):
    """根据任意提示词哈希生成独一无二的工业风对称机械徽章"""
    digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
    sides = 6 + (digest[0] % 3) * 2  # 6, 8, or 10 边对称
    spokes = sides
    inner_ratio = 0.42 + (digest[1] % 20) * 0.01

    def reg_poly(r: float, n: int, rot_deg: float = -90.0):
        pts = []
        for i in range(n):
            ang = math.radians(rot_deg + i * 360.0 / n)
            pts.append((CX + r * math.cos(ang), CY + r * math.sin(ang)))
        return pts

    # 外框齿轮/多边形环
    draw.polygon(reg_poly(405, sides), fill=0)
    draw.polygon(reg_poly(350, sides), fill=255)

    # 星芒核心
    star_pts = []
    for i in range(spokes * 2):
        r = 320 if i % 2 == 0 else int(320 * inner_ratio)
        ang = math.radians(-90.0 + i * 180.0 / spokes)
        star_pts.append((CX + r * math.cos(ang), CY + r * math.sin(ang)))
    draw.polygon(star_pts, fill=0)

    # 中心镂空与二级嵌套
    draw.polygon(reg_poly(175, sides, rot_deg=-90.0 + 180.0 / sides), fill=255)
    draw.polygon(reg_poly(112, sides, rot_deg=-90.0), fill=0)
    draw.ellipse((CX - 46, CY - 46, CX + 46, CY + 46), fill=255)

    # 装饰铆钉镂空孔
    for i in range(sides):
        ang = math.radians(-90.0 + i * 360.0 / sides)
        px = CX + 255 * math.cos(ang)
        py = CY + 255 * math.sin(ang)
        draw.ellipse((px - 22, py - 22, px + 22, py + 22), fill=255)


def generate_mock_image(raw_prompt: str) -> bytes:
    """无需外部生图 API 的高对比度程序化徽章生成器"""
    img = Image.new("L", (CANVAS, CANVAS), color=255)
    draw = ImageDraw.Draw(img)
    text = raw_prompt.lower()

    if any(k in text for k in ["狼", "wolf", "赛博", "cyber", "机械", "mecha", "犬"]):
        _draw_cyber_wolf(draw)
    elif any(k in text for k in ["山", "mountain", "露营", "camp", "树", "自然", "森林"]):
        _draw_mountain_badge(draw)
    elif any(k in text for k in ["猫", "cat", "狐", "fox", "折纸", "origami"]):
        _draw_origami_cat(draw)
    else:
        _draw_procedural_crest(draw, raw_prompt)

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()


async def generate_image(
    enhanced_prompt: str,
    raw_prompt: str,
    force_mock: bool = False,
) -> Tuple[bytes, str]:
    """
    生成高对比度底图（PNG bytes）。
    优先级：force_mock -> SiliconFlow(Flux) -> OpenAI(DALL-E 3) -> 本地程序化兜底
    """
    if force_mock:
        return generate_mock_image(raw_prompt), "local-procedural-studio"

    # 1. 尝试 SiliconFlow (硅基流动 Flux)
    sf_key = os.getenv("SILICONFLOW_API_KEY", "").strip()
    if sf_key:
        sf_model = os.getenv("SILICONFLOW_MODEL", "black-forest-labs/FLUX.1-schnell")
        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                resp = await client.post(
                    "https://api.siliconflow.cn/v1/images/generations",
                    headers={
                        "Authorization": f"Bearer {sf_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": sf_model,
                        "prompt": enhanced_prompt,
                        "image_size": "1024x1024",
                        "num_inference_steps": 4 if "schnell" in sf_model.lower() else 20,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                images = data.get("images") or data.get("data") or []
                if images:
                    first = images[0]
                    if "url" in first and first["url"]:
                        img_resp = await client.get(first["url"])
                        img_resp.raise_for_status()
                        return img_resp.content, f"siliconflow ({sf_model})"
                    if "b64_json" in first and first["b64_json"]:
                        return base64.b64decode(first["b64_json"]), f"siliconflow ({sf_model})"
        except Exception as e:
            print(f"[image_gen] SiliconFlow 调用失败，自动降级: {e}")

    # 2. 尝试 OpenAI DALL-E 3
    oa_key = os.getenv("OPENAI_API_KEY", "").strip()
    if oa_key:
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/images/generations",
                    headers={
                        "Authorization": f"Bearer {oa_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": "dall-e-3",
                        "prompt": enhanced_prompt,
                        "size": "1024x1024",
                        "response_format": "b64_json",
                    },
                )
                resp.raise_for_status()
                b64_data = resp.json()["data"][0]["b64_json"]
                return base64.b64decode(b64_data), "openai (dall-e-3)"
        except Exception as e:
            print(f"[image_gen] OpenAI 生图失败，自动降级: {e}")

    # 3. 无外部 Key 或网络异常 -> 稳定兜底，演示绝不翻车
    return generate_mock_image(raw_prompt), "local-procedural-studio (fallback)"