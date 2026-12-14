import * as Blockly from 'blockly/core';
import './blocks';
import { toolbox } from './toolbox';

export { Blockly };
export { workspaceToIR, CompileError } from './generator';
export { saveWorkspace, loadWorkspace, loadStarter } from './serialization';

export function createWorkspace(element: HTMLElement): Blockly.WorkspaceSvg {
  return Blockly.inject(element, {
    theme: Blockly.Theme.defineTheme('rbide-industrial', {
      name: 'rbide-industrial', base: Blockly.Themes.Classic,
      componentStyles: { workspaceBackgroundColour: '#192229', toolboxBackgroundColour: '#202a32',
        toolboxForegroundColour: '#d6e2e8', flyoutBackgroundColour: '#28353f', flyoutForegroundColour: '#d6e2e8',
        flyoutOpacity: 1, scrollbarColour: '#526976', insertionMarkerColour: '#80c3cd' },
    }),
    toolbox,
    renderer: 'geras',
    trashcan: true,
    sounds: false,
    grid: { spacing: 24, length: 2, colour: '#34434d', snap: false },
    move: { scrollbars: true, drag: true, wheel: true },
    zoom: { controls: true, wheel: false, startScale: 0.9, maxScale: 1.4, minScale: 0.45, scaleSpeed: 1.1 },
    maxBlocks: 500,
  });
}

export function markIssues(workspace: Blockly.WorkspaceSvg, issues: { block_id: string | null; message: string }[]): void {
  const messages = new Map<string, string[]>();
  for (const issue of issues) {
    if (issue.block_id) messages.set(issue.block_id, [...(messages.get(issue.block_id) ?? []), issue.message]);
  }
  for (const block of workspace.getAllBlocks(false)) {
    const diagnostic = messages.get(block.id);
    block.setWarningText(diagnostic?.join('\n') ?? null, 'robot-diagnostics');
    block.getSvgRoot()?.classList.toggle('robot-block-issue', Boolean(diagnostic));
  }
}

export function focusBlock(workspace: Blockly.WorkspaceSvg, id: string): void {
  const block = workspace.getBlockById(id);
  if (!block) return;
  let ancestor = block.getSurroundParent();
  while (ancestor) {
    ancestor.setCollapsed(false);
    ancestor = ancestor.getSurroundParent();
  }
  block.select();
  workspace.centerOnBlock(id);
}
