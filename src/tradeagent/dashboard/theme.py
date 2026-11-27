"""Colors, CSS and chart styling for the dashboard (dark by default, light on request).

Palette roles follow the data-viz reference palette: one accent hue for single series, a fixed categorical
order for comparisons, reserved status colors that always come with an icon or a sign, hairline grids.
"""

from __future__ import annotations

from typing import Any

PALETTES: dict[str, dict[str, Any]] = {
    "dark": {
        "page": "#0d0d0d", "surface": "#1a1a19", "surface_2": "#222220", "border": "rgba(255,255,255,0.10)",
        "text": "#ffffff", "text_2": "#c3c2b7", "muted": "#898781", "grid": "#2c2c2a", "axis": "#383835",
        "accent": "#3987e5", "profit": "#0ca30c", "loss": "#e66767", "neutral": "#383835",
        "series": ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9", "#e66767"],
    },
    "light": {
        "page": "#f9f9f7", "surface": "#fcfcfb", "surface_2": "#f0efec", "border": "rgba(11,11,11,0.10)",
        "text": "#0b0b0b", "text_2": "#52514e", "muted": "#898781", "grid": "#e1e0d9", "axis": "#c3c2b7",
        "accent": "#2a78d6", "profit": "#006300", "loss": "#d03b3b", "neutral": "#e1e0d9",
        "series": ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"],
    },
}
STATUS = {"good": "#0ca30c", "warning": "#fab219", "serious": "#ec835a", "critical": "#d03b3b"}
STATUS_ICON = {"good": "check_circle", "warning": "warning", "serious": "error", "critical": "cancel", "idle": "radio_button_unchecked"}


def css(mode: str) -> str:
    p = PALETTES[mode]
    return f"""
    :root {{ --page: {p['page']}; --surface: {p['surface']}; --surface-2: {p['surface_2']}; --border: {p['border']};
             --text: {p['text']}; --text-2: {p['text_2']}; --muted: {p['muted']}; --accent: {p['accent']};
             --profit: {p['profit']}; --loss: {p['loss']}; --grid: {p['grid']}; }}
    body {{ background: var(--page); color: var(--text); font-size: 14px;
            font-family: Inter, system-ui, -apple-system, "Segoe UI", sans-serif; -webkit-font-smoothing: antialiased; }}
    .q-page, .nicegui-content {{ background: var(--page); }}
    .nicegui-content {{ padding: 24px 28px 48px; gap: 18px; }}
    .q-header {{ background: var(--surface) !important; color: var(--text) !important; border-bottom: 1px solid var(--border); }}
    .q-drawer {{ background: var(--surface) !important; border-right: 1px solid var(--border); }}
    .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 14px; box-shadow: none; padding: 18px 20px; }}
    .card-title {{ font-size: 15px; font-weight: 600; color: var(--text); letter-spacing: 0; }}
    .card-sub {{ font-size: 12.5px; color: var(--muted); line-height: 1.45; }}
    .section-label {{ font-size: 12px; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: .07em; }}
    .tile-label {{ font-size: 12.5px; color: var(--muted); font-weight: 500; }}
    .tile-value {{ font-size: 26px; font-weight: 700; line-height: 1.15; color: var(--text); letter-spacing: -0.01em; }}
    .tile-sub {{ font-size: 12px; color: var(--muted); }}
    .page-title {{ font-size: 24px; font-weight: 700; letter-spacing: -0.01em; }}
    .page-intro {{ font-size: 13.5px; color: var(--text-2); max-width: 900px; line-height: 1.5; }}
    .segmented {{ display: inline-flex; gap: 2px; padding: 3px; border-radius: 10px; background: var(--surface-2);
                  border: 1px solid var(--border); }}
    .seg-btn {{ border-radius: 8px !important; color: var(--text-2) !important; padding: 2px 12px !important; min-height: 32px; }}
    .seg-btn.seg-on {{ background: var(--accent) !important; color: #fff !important; cursor: default; }}
    .seg-btn.seg-on.seg-live {{ background: #d03b3b !important; }}
    .notice {{ border-radius: 10px; padding: 9px 12px; background: rgba(250,178,25,0.09); border: 1px solid rgba(250,178,25,0.35); }}
    .page-tabs {{ border-bottom: 1px solid var(--border); }}
    .page-tabs .q-tab {{ min-height: 44px; padding: 0 18px; font-size: 14px; color: var(--text-2); }}
    .page-tabs .q-tab--active {{ color: var(--text); }}
    .q-tabs__content .q-tab__indicator {{ height: 3px; border-radius: 3px 3px 0 0; }}
    .kv-row {{ display: flex; justify-content: space-between; align-items: center; padding: 6px 0;
               border-bottom: 1px solid var(--border); font-size: 13.5px; }}
    .kv-row:last-child {{ border-bottom: none; }}
    .brand-mark {{ width: 30px; height: 30px; border-radius: 9px; background: var(--accent); color: #fff;
                   display: flex; align-items: center; justify-content: center; }}
    .muted {{ color: var(--muted); }} .text-2 {{ color: var(--text-2); }}
    .profit {{ color: var(--profit) !important; }} .loss {{ color: var(--loss) !important; }}
    .num {{ font-variant-numeric: tabular-nums; }}
    #busy-bar {{ position: fixed; top: 0; left: 0; height: 3px; width: 0; z-index: 9999; background: var(--accent);
                 opacity: 0; pointer-events: none; transition: opacity .15s; }}
    #busy-bar.on {{ opacity: 1; animation: busy-run 1.1s ease-in-out infinite; }}
    @keyframes busy-run {{ 0% {{ left: 0; width: 0; }} 50% {{ left: 25%; width: 50%; }} 100% {{ left: 100%; width: 0; }} }}
    .nav-item {{ border-radius: 10px; margin: 2px 10px; padding: 9px 12px !important; color: var(--text-2); }}
    .nav-item.active {{ background: rgba(57,135,229,0.14); color: var(--text); font-weight: 600;
                        box-shadow: inset 3px 0 0 var(--accent); }}
    .nav-item:hover {{ background: var(--surface-2); color: var(--text); }}
    .pill {{ display: inline-flex; align-items: center; gap: 6px; padding: 4px 11px; border-radius: 999px;
             font-size: 12px; font-weight: 600; border: 1px solid var(--border); background: var(--surface-2); }}
    .q-table__container {{ background: var(--surface) !important; border: 1px solid var(--border); border-radius: 12px;
                           box-shadow: none; overflow: hidden; }}
    .card .q-table__container {{ border: none; border-radius: 0; background: transparent !important; }}
    .q-table thead tr {{ background: var(--surface-2); }}
    .q-table thead th {{ color: var(--text-2); font-weight: 600; font-size: 12px; text-transform: none; }}
    .q-table tbody td {{ font-variant-numeric: tabular-nums; font-size: 13px; }}
    .q-table tbody tr:hover {{ background: var(--surface-2); }}
    .q-table tbody tr {{ cursor: pointer; }}
    .q-tab {{ text-transform: none; font-weight: 600; }}
    .q-btn {{ text-transform: none; }}
    .q-tab-panel {{ width: 100%; }} .q-tab-panels {{ width: 100%; }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 16px; width: 100%; }}
    .chart-empty {{ height: 100%; min-height: 200px; display: flex; align-items: center; justify-content: center; }}
    .feed-row {{ border-bottom: 1px solid var(--border); padding: 8px 0; }}
    .feed-row:last-child {{ border-bottom: none; }}
    .step-box {{ background: var(--surface-2); border-radius: 10px; padding: 10px 12px; min-width: 150px; flex: 1; }}
    .kv-key {{ color: var(--muted); font-size: 12px; }} .kv-value {{ font-size: 14px; font-variant-numeric: tabular-nums; }}
    .codeblock {{ font-family: Consolas, "Cascadia Mono", monospace; font-size: 12px; white-space: pre-wrap;
                  background: var(--surface-2); border-radius: 8px; padding: 10px; max-height: 520px; overflow: auto; }}
    .markdown-body h1 {{ font-size: 20px; }} .markdown-body h2 {{ font-size: 17px; margin-top: 18px; }}
    .markdown-body table {{ border-collapse: collapse; font-size: 13px; }}
    .markdown-body td, .markdown-body th {{ border: 1px solid var(--border); padding: 4px 8px; }}
    """


def chart_base(mode: str) -> dict[str, Any]:
    """Shared ECharts styling: recessive axes and grid, tooltip on hover, no animation flicker on refresh."""
    p = PALETTES[mode]
    axis = {"axisLine": {"lineStyle": {"color": p["axis"]}}, "axisTick": {"show": False},
            "axisLabel": {"color": p["muted"], "fontSize": 11}, "splitLine": {"lineStyle": {"color": p["grid"], "width": 1}}}
    return {
        "backgroundColor": "transparent",
        "animation": False,
        "textStyle": {"fontFamily": "Inter, system-ui, -apple-system, Segoe UI, sans-serif", "color": p["text_2"]},
        "grid": {"left": 8, "right": 16, "top": 28, "bottom": 8, "containLabel": True},
        "tooltip": {"trigger": "axis", "backgroundColor": p["surface"], "borderColor": p["axis"],
                    "textStyle": {"color": p["text"], "fontSize": 12}, "axisPointer": {"lineStyle": {"color": p["muted"]}}},
        "legend": {"textStyle": {"color": p["text_2"], "fontSize": 12}, "top": 0, "icon": "roundRect", "itemWidth": 12, "itemHeight": 4},
        "xAxis": {**axis, "splitLine": {"show": False}},
        "yAxis": {**axis, "axisLine": {"show": False}},
    }
