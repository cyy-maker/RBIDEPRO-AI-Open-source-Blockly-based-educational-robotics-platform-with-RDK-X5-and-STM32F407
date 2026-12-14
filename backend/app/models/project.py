from typing import Any

from pydantic import Field

from app.models.ir import StrictModel


class ProjectInput(StrictModel):
    project_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    project_name: str = Field(min_length=1, max_length=120)
    robot_id: str = Field(min_length=1, max_length=64)
    workspace_json: dict[str, Any]
    robot_ir: dict[str, Any]
    created_at: str | None = None
    updated_at: str | None = None
