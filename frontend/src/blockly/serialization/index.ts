import * as Blockly from 'blockly/core';

export function saveWorkspace(workspace: Blockly.Workspace): object {
  return Blockly.serialization.workspaces.save(workspace);
}

export function loadWorkspace(workspace: Blockly.Workspace, state: object): void {
  if (!state || typeof state !== 'object' || Array.isArray(state)) throw new Error('项目中的积木数据格式无效。');
  if (JSON.stringify(state).length > 2_000_000) throw new Error('项目过大，请使用 2 MB 以内的积木项目。');
  const previous = saveWorkspace(workspace);
  try {
    Blockly.serialization.workspaces.load(state, workspace);
  } catch {
    Blockly.serialization.workspaces.load(previous, workspace);
    throw new Error('无法打开积木数据，已保留原程序。请检查项目格式。');
  }
}

export function loadStarter(workspace: Blockly.Workspace): void {
  loadWorkspace(workspace, {
    blocks: {
      languageVersion: 0,
      blocks: [{
        type: 'hg_start', id: 'starter_start', x: 36, y: 32,
        next: { block: {
          type: 'hg_speed', id: 'starter_speed', fields: { SPEED: 30 },
          next: { block: {
            type: 'hg_forward', id: 'starter_forward', fields: { DISTANCE: 100 },
            next: { block: {
              type: 'hg_turn_left', id: 'starter_turn', fields: { ANGLE: 90 },
              next: { block: { type: 'hg_stop', id: 'starter_stop' } },
            } },
          } },
        } },
      }],
    },
  });
}
