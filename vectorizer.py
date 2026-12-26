import math
from typing import Dict, List, Tuple

import cv2
import numpy as np


def _contour_to_svg_subpath(
    contour: np.ndarray,
    smoothness: float,
    use_bezier: bool = True,
) -> Tuple[str, int]:
    """
    将 OpenCV 轮廓转为闭合 SVG path 子路径。
    返回: (path_d_str, anchor_node_count)
    """
    peri = cv2.arcLength(contour, closed=True)
    if peri < 1e-3:
        return "", 0

    # 根据平滑度计算 Douglas-Peucker 简化阈值，同时限制上限避免吞掉小细节（如眼睛）
    raw_eps = 0.35 + smoothness * 0.75
    epsilon = min(raw_eps, 0.025 * peri)
    approx = cv2.approxPolyDP(contour, epsilon, closed=True)
    pts = approx.reshape(-1, 2).astype(np.float64)
    n = len(pts)
    if n < 3:
        return "", 0

    if (not use_bezier) or smoothness < 0.35:
        cmds = [f"M {pts[0][0]:.2f} {pts[0][1]:.2f}"]
        for i in range(1, n):
            cmds.append(f"L {pts[i][0]:.2f} {pts[i][1]:.2f}")
        cmds.append("Z")
        return " ".join(cmds), n

    # 中点二次贝塞尔平滑（保证闭合处 C1 连续，且绝不产生样条过冲尖刺）
    mx_start = (pts[-1][0] + pts[0][0]) * 0.5
    my_start = (pts[-1][1] + pts[0][1]) * 0.5
    cmds = [f"M {mx_start:.2f} {my_start:.2f}"]
    for i in range(n):
        p = pts[i]
        p_next = pts[(i + 1) % n]
        mx = (p[0] + p_next[0]) * 0.5
        my = (p[1] + p_next[1]) * 0.5
        cmds.append(f"Q {p[0]:.2f} {p[1]:.2f} {mx:.2f} {my:.2f}")
    cmds.append("Z")
    return " ".join(cmds), n


def _remove_small_components(binary_mask: np.ndarray, min_area: int) -> np.ndarray:
    """剔除二值图中的孤立像素噪点"""
    if min_area <= 0:
        return binary_mask
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(binary_mask, connectivity=8)
    cleaned = np.zeros_like(binary_mask)
    for label_id in range(1, num_labels):
        if stats[label_id, cv2.CC_STAT_AREA] >= min_area:
            cleaned[labels == label_id] = 255
    return cleaned


def vectorize_image(
    image_bytes: bytes,
    smoothness: float = 2.5,
    threshold: int = 0,
    cut_offset: int = 18,
    width_mm: float = 50.0,
    height_mm: float = 50.0,
    min_area: int = 30,
    use_bezier: bool = True,
) -> Dict:
    """
    核心矢量化与工业双图层分离引擎。
    - Engrave Layer (雕刻层): 纯黑矢量填充 (#000000)，使用 evenodd 完美保留多层镂空
    - Cut Layer (切割层): 红色闭合描边 (#FF0000)，支持形态学外扩刀版偏移
    """
    # 1. 解码位图
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError("无法解码图像数据，请确认上传的是有效的 PNG/JPG 文件")

    # 处理带透明通道的 PNG（透明背景铺白底）
    if img.ndim == 3 and img.shape[2] == 4:
        alpha = img[:, :, 3:4].astype(np.float32) / 255.0
        rgb = img[:, :, :3].astype(np.float32)
        white_bg = np.full_like(rgb, 255.0)
        composited = (rgb * alpha + white_bg * (1.0 - alpha)).astype(np.uint8)
        gray = cv2.cvtColor(composited, cv2.COLOR_BGR2GRAY)
    elif img.ndim == 3:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    else:
        gray = img

    # 统一缩放到最大边 1024px，保证滑块拖拽毫秒级响应
    h0, w0 = gray.shape[:2]
    max_dim = max(h0, w0)
    if max_dim > 1024:
        scale = 1024.0 / max_dim
        gray = cv2.resize(gray, (int(w0 * scale), int(h0 * scale)), interpolation=cv2.INTER_AREA)

    # 自动检测黑底白图并反色（看四周边缘像素中位数）
    border_pixels = np.concatenate([gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]])
    if float(np.median(border_pixels)) < 127.0:
        gray = 255 - gray

    # 2. 四周安全白边填充（防止膨胀外框被画布裁断，确保切割路径 100% 闭合）
    pad = max(48, cut_offset + 24)
    gray = cv2.copyMakeBorder(
        gray, pad, pad, pad, pad, borderType=cv2.BORDER_CONSTANT, value=255
    )
    h, w = gray.shape[:2]

    # 3. 轻量高斯滤波去噪 + 二值化（前景图案为 255，背景为 0）
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    if threshold <= 0:
        _, binary = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    else:
        t = max(1, min(254, int(threshold)))
        _, binary = cv2.threshold(blurred, t, 255, cv2.THRESH_BINARY_INV)

    # 剔除细小噪点颗粒
    clean_mask = _remove_small_components(binary, min_area=min_area)

    # 4. 提取内部雕刻层（Engrave Layer）—— RETR_TREE + fill-rule="evenodd"
    engrave_contours, _ = cv2.findContours(
        clean_mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_NONE
    )
    engrave_subpaths: List[str] = []
    engrave_nodes = 0
    for cnt in engrave_contours:
        if cv2.contourArea(cnt) < min_area:
            continue
        sub_d, nodes = _contour_to_svg_subpath(cnt, smoothness=smoothness, use_bezier=use_bezier)
        if sub_d:
            engrave_subpaths.append(sub_d)
            engrave_nodes += nodes

    # 5. 提取外轮廓切割层（Cut Layer）—— 形态学外扩刀版 + RETR_EXTERNAL
    if cut_offset > 0:
        k_size = cut_offset * 2 + 1
        dilate_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_size, k_size))
        cut_mask = cv2.dilate(clean_mask, dilate_kernel, iterations=1)
        # 轻量闭运算平滑凹角，避免激光头频繁急转弯烧焦木板边缘
        close_k = max(5, (cut_offset // 2) * 2 + 1)
        close_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (close_k, close_k))
        cut_mask = cv2.morphologyEx(cut_mask, cv2.MORPH_CLOSE, close_kernel)
    else:
        cut_mask = clean_mask.copy()

    cut_contours, _ = cv2.findContours(
        cut_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE
    )
    cut_subpaths: List[str] = []
    cut_nodes = 0
    cut_perimeter_px = 0.0
    for cnt in cut_contours:
        if cv2.contourArea(cnt) < max(min_area * 3, 120):
            continue
        # 切割层适当比雕刻层更平滑一点，保证切割机械臂运动流畅
        sub_d, nodes = _contour_to_svg_subpath(
            cnt, smoothness=max(smoothness, 1.2), use_bezier=use_bezier
        )
        if sub_d:
            cut_subpaths.append(sub_d)
            cut_nodes += nodes
            cut_perimeter_px += cv2.arcLength(cnt, closed=True)

    # 6. 计算真实物理制造指标
    mm_per_px_x = width_mm / float(w)
    mm_per_px_y = height_mm / float(h)
    mm_per_px_avg = (mm_per_px_x + mm_per_px_y) * 0.5

    cut_length_mm = round(cut_perimeter_px * mm_per_px_avg, 1)
    engrave_pixels = int(np.count_nonzero(clean_mask))
    engrave_area_mm2 = round(engrave_pixels * mm_per_px_x * mm_per_px_y, 1)
    # 估算 10W 二极管激光机加工耗时（切割 ~12mm/s + 面雕 ~65mm²/s + 走空开销）
    est_laser_time_sec = round(cut_length_mm / 12.0 + engrave_area_mm2 / 65.0 + 3.0, 1)

    # 工业激光标准红线宽度（屏幕预览可见 + 兼顾物理 mm 比例，约 0.25mm）
    stroke_width_user = max(1.8, round(0.25 / mm_per_px_avg, 2))

    # 7. 组装标准生产级 SVG（带规范图层 ID，兼容 LightBurn / xTool Creative Space / Illustrator）
    engrave_d = " ".join(engrave_subpaths)
    cut_d = " ".join(cut_subpaths)

    svg_parts = [
        f'<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{width_mm:.1f}mm" height="{height_mm:.1f}mm" '
            f'viewBox="0 0 {w} {h}" '
            f'data-generator="Prompt2Cut-Studio">'
        ),
        (
            f'  <!-- Prompt2Cut Manufacturing SVG | Size: {width_mm:.1f}x{height_mm:.1f}mm | '
            f'Cut Length: {cut_length_mm}mm | Nodes: {cut_nodes + engrave_nodes} -->'
        ),
        '  <g id="layer-engrave" data-layer="engrave" data-operation="Laser Engrave (Fill)">',
    ]
    if engrave_d:
        svg_parts.append(
            f'    <path id="engrave-compound-path" d="{engrave_d}" '
            f'fill="#000000" fill-rule="evenodd" stroke="none" />'
        )
    svg_parts.append("  </g>")

    svg_parts.append(
        '  <g id="layer-cut" data-layer="cut" data-operation="Laser Cut (Outline)">'
    )
    if cut_d:
        svg_parts.append(
            f'    <path id="cut-outline-path" d="{cut_d}" '
            f'fill="none" stroke="#FF0000" stroke-width="{stroke_width_user}" '
            f'stroke-linecap="round" stroke-linejoin="round" />'
        )
    svg_parts.append("  </g>")
    svg_parts.append("</svg>")

    return {
        "svg_content": "\n".join(svg_parts),
        "stats": {
            "width_mm": round(width_mm, 1),
            "height_mm": round(height_mm, 1),
            "cut_length_mm": cut_length_mm,
            "engrave_area_mm2": engrave_area_mm2,
            "cut_paths_count": len(cut_subpaths),
            "engrave_paths_count": len(engrave_subpaths),
            "total_nodes": cut_nodes + engrave_nodes,
            "cut_nodes": cut_nodes,
            "engrave_nodes": engrave_nodes,
            "est_laser_time_sec": est_laser_time_sec,
        },
    }