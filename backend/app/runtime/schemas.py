from typing import Literal

from pydantic import Field

from app.models.ir import StrictModel


class RuntimeDiagnosis(StrictModel):
    severity: Literal["info", "warning", "error", "critical"]
    type: Literal["collision", "stuck", "path", "program", "sensor", "other"]
    block_id: str | None
    message: str = Field(min_length=1, max_length=2000)
    reason: str = Field(max_length=2000)
    suggestion: str = Field(max_length=2000)


class RuntimeAnalysisResponse(StrictModel):
    status: Literal["normal", "warning", "error"]
    summary: str = Field(min_length=1, max_length=4000)
    diagnosis: list[RuntimeDiagnosis] = Field(max_length=100)
    source: Literal["deepseek", "local"]
    model: str | None = None
    run_id: str
