#!/usr/bin/env python3
"""抓取模型数据（骨架占位，未实现）。

真实实现时必须遵守：
  1. 只抓取公开网页；抓取前读取并遵守目标站点的 robots.txt，被禁止的路径直接跳过；
  2. 带明确 User-Agent、限速、有限重试；单个来源失败不得清空已有数据；
  3. 每条记录写入 sources[]、fetched_at、confidence（high / medium / low）；
  4. 拿不到的价格或参数写 null，status 置为 "pending"（页面显示「待核实」），禁止估算或编造；
  5. 写回前必须通过 data/models.schema.json 校验。
"""
import sys

if __name__ == "__main__":
    print("[fetch] 骨架阶段：抓取逻辑未实现，跳过（退出码 0）。")
    sys.exit(0)
