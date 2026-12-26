import base64
import os
import uuid
from collections import OrderedDict
from typing import Dict

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from image_gen import generate_image
from llm_helper import enhance_prompt
from vectorizer import vectorize_image

load_dotenv()

app = FastAPI(
    title="Prompt2Cut Studio API",
    description="一句话生成可激光切割/雕刻的双图层矢量图案（SVG）工坊",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 确保 static 目录存在并挂载
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

# 简单的 LRU 内存缓存，保存最近 40 个生成任务的原始位图，拖动滑块时毫秒级重算不重复扣 API 费用
MAX_JOBS = 40
JOB_STORE: "OrderedDict[str, Dict]" = OrderedDict()


def _save_job(job_id: str, payload: Dict):
    JOB_STORE[job_id] = payload
    JOB_STORE.move_to_end(job_id)
    while len(JOB_STORE) > MAX_JOBS:
        JOB_STORE.popitem(last=False)


class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=300, description="用户自然语言灵感")
    style: str = Field("cyber_badge", description="风格预设: cyber_badge | minimal_line | retro_stamp | origami")
    force_mock: bool = Field(False, description="是否强制使用本地离线程序化生成器")
    smoothness: float = Field(2.5, ge=0.0, le=10.0)
    threshold: int = Field(0, ge=0, le=250, description="0 表示自动 Otsu 阈值")
    cut_offset: int = Field(18, ge=0, le=50, description="切割层外扩偏移像素")
    width_mm: float = Field(50.0, ge=10.0, le=500.0)
    height_mm: float = Field(50.0, ge=10.0, le=500.0)
    use_bezier: bool = Field(True)


class VectorizeRequest(BaseModel):
    job_id: str
    smoothness: float = Field(2.5, ge=0.0, le=10.0)
    threshold: int = Field(0, ge=0, le=250)
    cut_offset: int = Field(18, ge=0, le=50)
    width_mm: float = Field(50.0, ge=10.0, le=500.0)
    height_mm: float = Field(50.0, ge=10.0, le=500.0)
    min_area: int = Field(30, ge=0, le=500)
    use_bezier: bool = Field(True)


@app.get("/")
async def index():
    index_path = os.path.join("static", "index.html")
    if not os.path.exists(index_path):
        return {"message": "后端已启动！请把 static/index.html 放进来刷新页面即可打开工作台。"}
    return FileResponse(index_path)


@app.get("/api/health")
async def health():
    sf_model = os.getenv("SILICONFLOW_MODEL", "black-forest-labs/FLUX.1-schnell").strip()
    ds_model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat").strip()
    return {
        "status": "ok",
        "deepseek_configured": bool(os.getenv("DEEPSEEK_API_KEY", "").strip()),
        "deepseek_model": ds_model,
        "siliconflow_configured": bool(os.getenv("SILICONFLOW_API_KEY", "").strip()),
        "siliconflow_model": sf_model.split("/")[-1],  # 自动截取斜杠后面的短名，比如 Z-Image-Turbo
        "openai_configured": bool(os.getenv("OPENAI_API_KEY", "").strip()),
    }

@app.post("/api/generate")
async def api_generate(req: GenerateRequest):
    # Step 1: 意图转译
    enhanced_prompt, llm_provider = await enhance_prompt(req.prompt, req.style)

    # Step 2: 位图生成（无 Key 或勾选离线模式时自动走本地高颜值徽章引擎）
    img_bytes, img_provider = await generate_image(
        enhanced_prompt=enhanced_prompt,
        raw_prompt=req.prompt,
        force_mock=req.force_mock,
    )

    # Step 3: 矢量化 + 切割/雕刻图层分离
    vec_result = vectorize_image(
        image_bytes=img_bytes,
        smoothness=req.smoothness,
        threshold=req.threshold,
        cut_offset=req.cut_offset,
        width_mm=req.width_mm,
        height_mm=req.height_mm,
        use_bezier=req.use_bezier,
    )

    job_id = uuid.uuid4().hex[:10]
    _save_job(
        job_id,
        {
            "raw_prompt": req.prompt,
            "enhanced_prompt": enhanced_prompt,
            "image_bytes": img_bytes,
        },
    )

    raster_b64 = "data:image/png;base64," + base64.b64encode(img_bytes).decode("ascii")

    return {
        "job_id": job_id,
        "raw_prompt": req.prompt,
        "enhanced_prompt": enhanced_prompt,
        "llm_provider": llm_provider,
        "img_provider": img_provider,
        "raster_preview": raster_b64,
        "svg_content": vec_result["svg_content"],
        "stats": vec_result["stats"],
    }


@app.post("/api/upload")
async def api_upload(
    file: UploadFile = File(...),
    smoothness: float = Query(2.5, ge=0.0, le=10.0),
    threshold: int = Query(0, ge=0, le=250),
    cut_offset: int = Query(18, ge=0, le=50),
    width_mm: float = Query(50.0, ge=10.0, le=500.0),
    height_mm: float = Query(50.0, ge=10.0, le=500.0),
):
    img_bytes = await file.read()
    if not img_bytes:
        raise HTTPException(status_code=400, detail="上传文件为空")

    try:
        vec_result = vectorize_image(
            image_bytes=img_bytes,
            smoothness=smoothness,
            threshold=threshold,
            cut_offset=cut_offset,
            width_mm=width_mm,
            height_mm=height_mm,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    job_id = uuid.uuid4().hex[:10]
    _save_job(
        job_id,
        {
            "raw_prompt": file.filename or "uploaded_image",
            "enhanced_prompt": f"[Local Upload] {file.filename}",
            "image_bytes": img_bytes,
        },
    )
    mime = file.content_type or "image/png"
    raster_b64 = f"data:{mime};base64," + base64.b64encode(img_bytes).decode("ascii")

    return {
        "job_id": job_id,
        "raw_prompt": file.filename or "uploaded_image",
        "enhanced_prompt": f"本地位图直接矢量化：{file.filename}",
        "llm_provider": "direct-upload",
        "img_provider": "user-upload",
        "raster_preview": raster_b64,
        "svg_content": vec_result["svg_content"],
        "stats": vec_result["stats"],
    }


@app.post("/api/vectorize")
async def api_vectorize(req: VectorizeRequest):
    job = JOB_STORE.get(req.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务已过期或不存在，请重新生成")

    vec_result = vectorize_image(
        image_bytes=job["image_bytes"],
        smoothness=req.smoothness,
        threshold=req.threshold,
        cut_offset=req.cut_offset,
        width_mm=req.width_mm,
        height_mm=req.height_mm,
        min_area=req.min_area,
        use_bezier=req.use_bezier,
    )
    return {
        "job_id": req.job_id,
        "svg_content": vec_result["svg_content"],
        "stats": vec_result["stats"],
    }


@app.get("/api/export/{job_id}")
async def api_export(
    job_id: str,
    smoothness: float = Query(2.5, ge=0.0, le=10.0),
    threshold: int = Query(0, ge=0, le=250),
    cut_offset: int = Query(18, ge=0, le=50),
    width_mm: float = Query(50.0, ge=10.0, le=500.0),
    height_mm: float = Query(50.0, ge=10.0, le=500.0),
    use_bezier: bool = Query(True),
):
    job = JOB_STORE.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在，请重新生成")

    vec_result = vectorize_image(
        image_bytes=job["image_bytes"],
        smoothness=smoothness,
        threshold=threshold,
        cut_offset=cut_offset,
        width_mm=width_mm,
        height_mm=height_mm,
        use_bezier=use_bezier,
    )
    filename = f"prompt2cut_{job_id}_{int(width_mm)}x{int(height_mm)}mm.svg"
    return Response(
        content=vec_result["svg_content"].encode("utf-8"),
        media_type="image/svg+xml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)