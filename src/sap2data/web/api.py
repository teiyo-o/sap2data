"""Optional web service: POST a PDF, JPG or PNG to /parse and get JSON or YAML back. For UiPath, n8n and other tools.

    uvicorn sap2data.web.api:app --host 127.0.0.1 --port 8000

There is no login. Keep it on this computer or behind your own gateway.
"""

import tempfile
import threading
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import Response

from sap2data import ParseError, SapDocument, dollar as lone_dollar, exporter, parse_documents

MAX_BYTES = 50 * 1024 * 1024
app = FastAPI(title="sap2data")
one_at_a_time = threading.Lock()  # keeps the memory below the limit

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/parse", response_model=SapDocument | list[SapDocument])
def parse(
    file: UploadFile,
    format: Literal["json", "yaml"] = "json",
    llm: bool = True,
    dollar: Literal["CAD", "USD"] | None = None,
):
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(413, "The file is larger than 50 MB")

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "upload.pdf"  # a picture is known by its content, not by its name
        path.write_bytes(content)

        try:
            with one_at_a_time:
                documents = parse_documents(path, llm, dollar or lone_dollar.read())
        except ParseError as e:
            raise HTTPException(422, str(e).replace("upload.pdf", "The file")) from None

    for document in documents:
        document.metadata.source_file = Path(file.filename or "upload.pdf").name

    answer = documents[0] if len(documents) == 1 else documents  # a list only for a PDF with several documents
    if format == "yaml":
        return Response(exporter.dumps(answer, "yaml"), media_type="application/yaml")

    return answer
