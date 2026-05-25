import uvicorn
from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pathlib import Path
import io

from .scan_manager import scan_manager
from .schemas import ScanControlRequest, ScanStatus, PagedResponse, ReasoningDetail
from .config import cfg as backend_cfg

app = FastAPI(title="RSScan 后端", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.post("/api/scan/start")
async def api_scan_start(req: ScanControlRequest):
    try:
        scan_manager.start(req.scan_root, req.exclude_dirs, supported_ext=backend_cfg.supported_extensions)
        return JSONResponse({"ok": True, "message": "scan started"})
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/scan/pause")
async def api_scan_pause():
    scan_manager.pause()
    return {"ok": True}


@app.post("/api/scan/stop")
async def api_scan_stop():
    scan_manager.stop()
    return {"ok": True}


@app.get("/api/scan/status", response_model=ScanStatus)
async def api_scan_status():
    s = scan_manager.get_status()
    return s


@app.get("/api/scan/progress")
async def api_scan_progress():
    return scan_manager.get_status()


@app.get("/api/scan/errors")
async def api_scan_errors():
    return {"items": scan_manager.errors}


@app.get("/api/images/list")
async def api_images_list(page: int = 1, page_size: int = 20, search: str | None = None, image_type: str | None = None):
    data = scan_manager.list_images(page=page, page_size=page_size, search=search, image_type=image_type)
    return data


@app.get("/api/scan/ledger")
async def api_scan_ledger(page: int = 1, page_size: int = 20, search: str | None = None, image_type: str | None = None):
    return scan_manager.list_images(page=page, page_size=page_size, search=search, image_type=image_type)


@app.get("/api/scan/reasoning")
async def api_scan_reasoning(file_path: str):
    detail = scan_manager.get_reasoning(file_path)
    if detail is None:
        raise HTTPException(status_code=404, detail="record not found")
    return detail


@app.get("/api/images/statistics")
async def api_images_statistics():
    return scan_manager.statistics()


@app.get("/api/scan/stats")
async def api_scan_stats():
    stats = scan_manager.statistics()
    return {
        "distribution": stats["distribution"],
        "level": stats["level"],
    }


@app.get("/api/images/geo")
async def api_images_geo():
    return {"items": scan_manager.geo_features()}


@app.get("/api/scan/map-features")
async def api_scan_map_features():
    return {"items": scan_manager.geo_features()}


@app.get("/api/scan/alerts")
async def api_scan_alerts():
    return {"items": scan_manager.errors}


@app.get("/api/export/csv")
async def api_export_csv():
    try:
        content = scan_manager.export_csv_bytes()
        return StreamingResponse(io.BytesIO(content), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=rs_scan_report.csv"})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=False)
