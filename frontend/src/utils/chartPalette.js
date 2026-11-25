/**
 * 产量趋势图（计划 vs 实际）统一配色与样式
 *
 * 供 Dashboard.vue 与 Production.vue 共用，保证两处视觉一致。
 * 设计意图：
 * - 计划产量 = 琥珀橙虚线，作为「参照基准」，弱化但不消失；
 * - 实际产量 = 主题蓝实线 + 渐变面积，作为视觉重点；
 * - 两条线都用渐变面积替代原来的灰色平涂，白底浅色主题下层次更清楚。
 * 颜色与 Element Plus 的 warning/success 色系、大屏指标卡的蓝橙渐变保持一致。
 */

export const TREND_COLORS = {
  plan: '#e6a23c',
  actual: '#2f7de1',
}

/**
 * 竖直渐变色块（用于柱状图），让柱子有从亮到深的层次，而非纯色平涂。
 * 甘谷云路同款做法：顶部浅色 → 底部主色。
 */
export function barGradient(light, dark) {
  return {
    type: 'linear',
    x: 0, y: 0, x2: 0, y2: 1,
    colorStops: [
      { offset: 0, color: light },
      { offset: 1, color: dark },
    ],
  }
}

/**
 * 统一网格线：参照甘谷云路样式，只保留浅灰横向实线，不加纵向线。
 * 折线图（产量趋势、环境曲线）与柱状图（报警分布）共用同一套，保持两项目视觉一致。
 */
export const GRID_SPLIT_Y = {
  show: true,
  lineStyle: { color: '#e8edf3', width: 1, type: 'solid' },
}
export const GRID_SPLIT_X = { show: false }

/** 兼容旧引用：柱状图/折线图网格线均指向统一横向浅线配置。 */
export const BAR_SPLIT_LINE = GRID_SPLIT_Y

// 竖直方向渐变：顶部有颜色、底部接近透明，避免大面积色块压住网格线
function areaGradient(rgb, topOpacity, bottomOpacity) {
  return {
    type: 'linear',
    x: 0,
    y: 0,
    x2: 0,
    y2: 1,
    colorStops: [
      { offset: 0, color: `rgba(${rgb},${topOpacity})` },
      { offset: 1, color: `rgba(${rgb},${bottomOpacity})` },
    ],
  }
}

export const TREND_TOOLTIP = {
  trigger: 'axis',
  backgroundColor: 'rgba(255,255,255,.96)',
  borderColor: '#e5e9f0',
  borderWidth: 1,
  padding: [10, 14],
  textStyle: { color: '#1f2430', fontSize: 12 },
  extraCssText: 'box-shadow:0 6px 20px rgba(31,36,48,.10);border-radius:8px;',
  axisPointer: {
    type: 'line',
    lineStyle: { color: '#b9c2d0', type: 'dashed', width: 1 },
  },
}

export const TREND_LEGEND_ITEM = {
  itemWidth: 18,
  itemHeight: 10,
  itemGap: 20,
  textStyle: { color: '#4b5563' },
}

export const TREND_AXIS_LINE = { lineStyle: { color: '#d3d7de' } }
export const TREND_AXIS_LABEL = { color: '#6b7280' }
export const TREND_SPLIT_LINE = GRID_SPLIT_Y

/** 生成一条趋势线；每次返回新对象，避免 ECharts 复用同一份配置引用。 */
export function trendSeries(kind, name, data) {
  const isPlan = kind === 'plan'
  const color = isPlan ? TREND_COLORS.plan : TREND_COLORS.actual
  const rgb = isPlan ? '230,162,60' : '47,125,225'
  return {
    name,
    type: 'line',
    smooth: true,
    data: data || [],
    symbol: 'circle',
    symbolSize: isPlan ? 8 : 9,
    showSymbol: true,
    // 数据点：实心主色 + 白描边 + 轻微投影，确保每条连线上的节点清晰可见
    itemStyle: { color, borderColor: '#fff', borderWidth: 2.5, shadowColor: 'rgba(31,36,48,.15)', shadowBlur: 4 },
    // 连线本身加粗并强化，避免"只有点看不到线"的观感
    lineStyle: isPlan
      ? { color, width: 3, type: 'dashed' }
      : {
          color,
          width: 3.5,
          shadowColor: 'rgba(47,125,225,.32)',
          shadowBlur: 10,
          shadowOffsetY: 4,
        },
    areaStyle: {
      color: areaGradient(rgb, isPlan ? 0.22 : 0.3, isPlan ? 0.01 : 0.02),
    },
    emphasis: { focus: 'series' },
  }
}
