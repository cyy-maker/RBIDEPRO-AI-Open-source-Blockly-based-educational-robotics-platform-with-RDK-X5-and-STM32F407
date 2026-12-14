import type { Project } from '../types/ui';

const KEY = 'hg-robot-projects-v1';
export function listProjects(): Project[] {
  const value: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]');
  if (!Array.isArray(value)) throw new Error('本机项目数据格式错误，请先导出备份再处理。');
  return value.filter((p): p is Project => !!p && typeof p.project_id === 'string'
    && typeof p.project_name === 'string' && !!p.workspace_json)
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
}
export function saveProject(project: Project): void {
  const projects = listProjects().filter(p => p.project_id !== project.project_id);
  projects.unshift(project);
  try { localStorage.setItem(KEY, JSON.stringify(projects)); }
  catch { throw new Error('保存失败：浏览器存储空间不足或禁止存储。请释放空间后重试。'); }
}
