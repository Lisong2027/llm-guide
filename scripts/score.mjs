// 排名权重（唯一事实源）：build 时计算总分，前端只展示。
export const DIMENSIONS = [
  { key: "effect", label: "效果", weight: 0.45, color: "#22d3ee", hint: "评测与实测" },
  { key: "cost", label: "性价比", weight: 0.30, color: "#a855f7", hint: "能力 per 元" },
  { key: "speed", label: "速度", weight: 0.08, color: "#60a5fa", hint: "首字与吞吐" },
  { key: "stability", label: "稳定性", weight: 0.08, color: "#34d399", hint: "可用率与波动" },
  { key: "ecosystem", label: "生态", weight: 0.06, color: "#f472b6", hint: "工具链与社区" },
  { key: "privacy", label: "隐私", weight: 0.03, color: "#94a3b8", hint: "数据策略" },
];

/** 六维 0-100 分按权重加权，返回 0-100 一位小数。缺失维度按 0 计。 */
export function totalScore(scores = {}) {
  let sum = 0;
  for (const d of DIMENSIONS) {
    const v = Number(scores[d.key]);
    if (Number.isFinite(v)) sum += Math.min(100, Math.max(0, v)) * d.weight;
  }
  return Math.round(sum * 10) / 10;
}
