# Prompt2Cut Studio — 一句话生成可制造矢量图案（SVG）工坊

> 打通「自然语言灵感 → 生产级双图层矢量文件（SVG）」的最后一公里，专为桌面级激光雕刻/切割（xTool / LightBurn）及模切贴纸（Die-cut）创客场景打造的全栈 AIGC 工作台。

![工作台主界面](待拖入主界面截图)

## 核心痛点与解决思路

通用文生图模型输出的是含灰阶噪点的位图（PNG），无法直接用于激光切割或模切加工：
1. **无刀路与图层混淆**：缺乏闭合外轮廓切割路径，直接描摹易导致内部细节被切穿碎裂。
2. **AIGC 不可控与乱码**：普通中文 Prompt 易生成灰阶阴影、杂乱背景及崩坏文字。
3. **调参成本高**：每次微调若重新生图，延迟高且重复消耗 API 费用。

**Prompt2Cut 解决方案：**
- **工程 Prompt 意图转译**：接入非思考模式 `DeepSeek` 低延迟扩写，通过强约束 System Prompt 封杀灰阶、渐变与文字乱码。
- **工业双图层矢量化引擎**：基于 `OpenCV` 自研自动反色清洗、形态学膨胀外扩刀版（`#FF0000` Cut Layer）与 `RETR_TREE + evenodd` 镂空雕刻层（`#000000` Engrave Layer）分离算法，结合中点二次贝塞尔拟合消除折线抖动。
- **毫秒级交互与容灾兜底**：后端 LRU 内存缓存原图，前端滑块调节平滑度、刀版偏移与物理尺寸（mm）毫秒级重算且零额外生图费用；内置本地程序化兜底引擎（Fallback），断网/无 Key 亦可完整演示。

## AIGC Bad Case 调优对比（Before / After）

> 针对实测生图模型容易在徽章内强行生成乱码字母的问题，通过迭代工程 Prompt 约束，将直出纯净度与刀版闭合度大幅提升：

| 调优前（存在文字乱码与多余杂线） | 调优后（纯净黑白剪影 + 完整闭合红线刀版） |
| :---: | :---: |
| *(待拖入初版带乱码截图)* | *(待拖入纯净跃马 SVG 截图)* |

## 技术栈
- **后端**：Python 3.11 + FastAPI + OpenCV + NumPy + Pillow + httpx
- **AI 能力**：DeepSeek API（意图转译）+ SiliconFlow `Z-Image-Turbo` / OpenAI（文生图）+ 本地程序化兜底
- **前端**：原生 HTML5 + Tailwind CSS + Vanilla JS（支持 15× 无损缩放、椴木板材质预览与加工耗时遥测）

## 本地快速运行

```bash
# 1. 克隆仓库
git clone [https://github.com/你的用户名/Prompt2Cut-Studio.git](https://github.com/你的用户名/Prompt2Cut-Studio.git)
cd Prompt2Cut-Studio

# 2. 安装依赖（官方 PyPI 源）
pip install -r requirements.txt

# 3. 配置环境变量（可选，不配置也可默认使用本地离线演示引擎）
cp .env.example .env
# 编辑 .env 填入 DEEPSEEK_API_KEY 与 SILICONFLOW_API_KEY

# 4. 启动服务
python -m uvicorn main:app --reload --port 8000