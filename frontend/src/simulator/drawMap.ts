import type { Telemetry } from '../types/ui';

export function drawMap(canvas: HTMLCanvasElement, data: Telemetry | null) {
  const width = canvas.clientWidth, height = canvas.clientHeight;
  if (!width || !height) return;
  const ratio = Math.min(devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
    canvas.width = Math.round(width * ratio); canvas.height = Math.round(height * ratio);
  }
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const size = Math.min(width - 36, height - 30), scale = size / 8;
  const ox = width / 2, oy = height / 2;
  const point = (x: number, y: number) => [ox + x * scale, oy - y * scale] as const;
  ctx.fillStyle = '#f6fafb'; ctx.fillRect(ox - size / 2, oy - size / 2, size, size);
  ctx.font = '10px Segoe UI'; ctx.textAlign = 'center';
  for (let n = -4; n <= 4; n++) {
    ctx.strokeStyle = n === 0 ? '#c0d3dd' : '#e3ecef'; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(...point(n, -4)); ctx.lineTo(...point(n, 4));
    ctx.moveTo(...point(-4, n)); ctx.lineTo(...point(4, n)); ctx.stroke();
    if (n % 2 === 0) { ctx.fillStyle = '#7c8e99'; ctx.fillText(String(n), ox + n * scale, oy + size / 2 + 12); }
  }
  ctx.fillStyle = '#81939e'; ctx.fillText('X / 米', ox + size / 2 + 18, oy + 12); ctx.fillText('Y', ox - 10, oy - size / 2 + 12);
  for (const obstacle of data?.obstacles ?? []) {
    ctx.fillStyle = '#d3dee5'; ctx.strokeStyle = '#95a9b6';
    const [x, y] = point(obstacle.x, obstacle.y + obstacle.height);
    ctx.fillRect(x, y, obstacle.width * scale, obstacle.height * scale);
    ctx.strokeRect(x, y, obstacle.width * scale, obstacle.height * scale);
  }
  const line = (points: {x: number; y: number}[], color: string, dashed: boolean) => {
    if (!points.length) return;
    ctx.beginPath(); ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.setLineDash(dashed ? [5, 4] : []);
    points.forEach((p, i) => { const [x, y] = point(p.x, p.y); if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y); });
    ctx.stroke(); ctx.setLineDash([]);
  };
  line(data?.trail ?? [], '#23a293', false);
  line(data?.path ?? [], '#df9b3a', true);
  if (data?.target) {
    const [x, y] = point(data.target.x, data.target.y);
    ctx.strokeStyle = '#d78d24'; ctx.beginPath(); ctx.arc(x, y, 6, 0, Math.PI * 2); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x - 9, y); ctx.lineTo(x + 9, y); ctx.moveTo(x, y - 9); ctx.lineTo(x, y + 9); ctx.stroke();
  }
  const [x, y] = point(data?.x ?? 0, data?.y ?? 0);
  ctx.save(); ctx.translate(x, y); ctx.rotate(-(data?.yaw ?? 0) * Math.PI / 180);
  ctx.fillStyle = '#183f59';
  for (const wx of [-10, 6]) for (const wy of [-10, 6]) ctx.fillRect(wx, wy, 5, 5);
  ctx.fillStyle = '#207bab'; ctx.fillRect(-9, -7, 18, 14);
  ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.moveTo(10, 0); ctx.lineTo(1, -4); ctx.lineTo(1, 4); ctx.closePath(); ctx.fill();
  ctx.restore();
}
