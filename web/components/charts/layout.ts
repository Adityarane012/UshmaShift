// One horizontal geometry for every time chart and the tariff ribbon, so 09:00 is the same pixel
// in all of them (UI_SPEC §1, §3.2).
export const CHART_MARGIN = { top: 4, right: 12, bottom: 0, left: 0 } as const;
export const Y_AXIS_WIDTH = 56;
export const PLOT_LEFT = CHART_MARGIN.left + Y_AXIS_WIDTH;
export const PLOT_RIGHT = CHART_MARGIN.right;
export const MINUTES_PER_DAY = 1440;
