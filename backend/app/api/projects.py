import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.models.project import ProjectInput


class ProjectStore:
    """仅使用标准库 SQLite；每个操作短连接，支持后续替换前端本地存储。"""

    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS projects (
                project_id TEXT PRIMARY KEY, project_name TEXT NOT NULL,
                robot_id TEXT NOT NULL, workspace_json TEXT NOT NULL,
                robot_ir TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")

    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        return conn

    def save(self, project: ProjectInput) -> dict:
        workspace = json.dumps(project.workspace_json, ensure_ascii=False, allow_nan=False)
        ir = json.dumps(project.robot_ir, ensure_ascii=False, allow_nan=False)
        if len(workspace) + len(ir) > 1_000_000:
            raise ValueError("项目超过 1 MB，请减少积木数量。")
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute("""INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id) DO UPDATE SET project_name=excluded.project_name,
                robot_id=excluded.robot_id, workspace_json=excluded.workspace_json,
                robot_ir=excluded.robot_ir, updated_at=excluded.updated_at""",
                (project.project_id, project.project_name, project.robot_id, workspace, ir, now, now))
        return self.get(project.project_id)

    def list(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT project_id,project_name,robot_id,created_at,updated_at FROM projects ORDER BY updated_at DESC").fetchall()
        return [dict(row) for row in rows]

    def get(self, project_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if row is None:
            return None
        project = dict(row)
        project["workspace_json"] = json.loads(project["workspace_json"])
        project["robot_ir"] = json.loads(project["robot_ir"])
        return project
