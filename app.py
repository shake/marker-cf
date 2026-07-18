import asyncio
import json
import os
import shutil
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from marker.config.parser import ConfigParser
from marker.converters.pdf import PdfConverter
from marker.models import create_model_dict
from marker.output import text_from_rendered
from marker.settings import settings
from starlette.background import BackgroundTask


MODEL_STATE: dict[str, object] = {}
CONVERSION_LOCK = asyncio.Semaphore(1)
JOB_ROOT = Path("/tmp/marker-jobs")
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "100")) * 1024 * 1024
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")


@asynccontextmanager
async def lifespan(_: FastAPI):
    JOB_ROOT.mkdir(parents=True, exist_ok=True)
    MODEL_STATE["artifacts"] = await asyncio.to_thread(create_model_dict)
    yield
    MODEL_STATE.clear()


app = FastAPI(title="Marker CF", version="0.1.0", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, object]:
    return {
        "status": "ok",
        "device": settings.TORCH_DEVICE_MODEL,
        "models_loaded": "artifacts" in MODEL_STATE,
    }


def convert_pdf(
    input_path: Path,
    output_format: Literal["markdown", "html"],
    page_range: str | None,
    force_ocr: bool,
    redo_inline_math: bool,
    use_llm: bool,
) -> tuple[object, dict[str, object], dict[str, object]]:
    options: dict[str, object] = {
        "output_format": output_format,
        "disable_multiprocessing": True,
        "force_ocr": force_ocr,
        "redo_inline_math": redo_inline_math,
        "use_llm": use_llm,
        "gemini_model_name": GEMINI_MODEL,
    }
    if page_range:
        options["page_range"] = page_range

    parser = ConfigParser(options)
    config = parser.generate_config_dict()
    config["pdftext_workers"] = 1

    converter = PdfConverter(
        config=config,
        artifact_dict=MODEL_STATE["artifacts"],
        processor_list=parser.get_processors(),
        renderer=parser.get_renderer(),
        llm_service=parser.get_llm_service(),
    )
    rendered = converter(str(input_path))
    output, _, images = text_from_rendered(rendered)
    return output, images, rendered.metadata


async def save_upload(upload: UploadFile, destination: Path) -> None:
    size = 0
    first_chunk = True

    with destination.open("wb") as output:
        while chunk := await upload.read(1024 * 1024):
            if first_chunk:
                if not chunk.startswith(b"%PDF-"):
                    raise HTTPException(status_code=415, detail="File is not a PDF")
                first_chunk = False

            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="PDF exceeds upload limit")
            output.write(chunk)

    if size == 0:
        raise HTTPException(status_code=400, detail="PDF is empty")


def package_result(
    job_dir: Path,
    output: object,
    images: dict[str, object],
    metadata: dict[str, object],
    output_format: Literal["markdown", "html"],
) -> Path:
    result_dir = job_dir / "result"
    image_dir = result_dir / "images"
    image_dir.mkdir(parents=True)

    extension = "md" if output_format == "markdown" else "html"
    output_path = result_dir / f"document.{extension}"
    if isinstance(output, str):
        output_path.write_text(output, encoding="utf-8")
    else:
        output_path.write_text(json.dumps(output, ensure_ascii=False, default=str), encoding="utf-8")

    for filename, image in images.items():
        safe_name = Path(filename).name
        image.save(image_dir / safe_name, format=settings.OUTPUT_IMAGE_FORMAT)

    (result_dir / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )

    archive = shutil.make_archive(str(job_dir / "marker-result"), "zip", result_dir)
    return Path(archive)


@app.post("/convert")
async def convert(
    file: Annotated[UploadFile, File(description="PDF file")],
    output_format: Annotated[Literal["markdown", "html"], Form()] = "markdown",
    page_range: Annotated[str | None, Form()] = None,
    force_ocr: Annotated[bool, Form()] = False,
    redo_inline_math: Annotated[bool, Form()] = False,
    use_llm: Annotated[bool, Form()] = False,
) -> FileResponse:
    if use_llm and not os.getenv("GOOGLE_API_KEY"):
        raise HTTPException(status_code=503, detail="Gemini API key is not configured")

    job_id = uuid.uuid4().hex
    job_dir = Path(tempfile.mkdtemp(prefix=f"{job_id}-", dir=JOB_ROOT))
    input_path = job_dir / "source.pdf"

    try:
        await save_upload(file, input_path)
        async with CONVERSION_LOCK:
            output, images, metadata = await asyncio.to_thread(
                convert_pdf,
                input_path,
                output_format,
                page_range,
                force_ocr,
                redo_inline_math,
                use_llm,
            )
            archive = await asyncio.to_thread(
                package_result,
                job_dir,
                output,
                images,
                metadata,
                output_format,
            )
    except HTTPException:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Conversion failed: {exc}") from exc
    finally:
        await file.close()

    return FileResponse(
        archive,
        media_type="application/zip",
        filename=f"marker-{job_id}.zip",
        headers={"X-Marker-Job-Id": job_id, "Cache-Control": "no-store"},
        background=BackgroundTask(shutil.rmtree, job_dir, ignore_errors=True),
    )

