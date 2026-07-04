from __future__ import annotations

import argparse
from pathlib import Path


TRANSLATIONS: list[tuple[str, str]] = [
    ("Backtest Results", "回测结果"),
    ("Strategies:", "策略："),
    ("Run started:", "运行开始："),
    ("Run Information", "运行信息"),
    ("Performance Statistics", "绩效统计"),
    ("Account Summary", "账户摘要"),
    ("PnL Statistics (USDT)", "盈亏统计 (USDT)"),
    ("Returns Statistics", "收益率统计"),
    ("General Statistics", "常规统计"),
    ("Returns Volatility (252 days)", "收益率波动率（252日）"),
    ("Average Loss (Return)", "平均亏损收益率"),
    ("Average Win (Return)", "平均盈利收益率"),
    ("Average (Return)", "平均收益率"),
    ("Sharpe Ratio (252 days)", "夏普比率（252日）"),
    ("Sortino Ratio (252 days)", "索提诺比率（252日）"),
    ("Risk Return Ratio", "风险收益比"),
    ("Profit Factor", "盈利因子"),
    ("PnL% (total)", "总盈亏率"),
    ("PnL (total)", "总盈亏"),
    ("Max Winner", "最大单笔盈利"),
    ("Avg Winner", "平均盈利"),
    ("Min Winner", "最小盈利"),
    ("Max Loser", "最大单笔亏损"),
    ("Avg Loser", "平均亏损"),
    ("Min Loser", "最小亏损"),
    ("Expectancy", "期望值"),
    ("Win Rate", "胜率"),
    ("Long Ratio", "多头占比"),
    ("Metric", "指标"),
    ("Value", "数值"),
    ("Run ID", "运行 ID"),
    ("Run started", "运行开始"),
    ("Run finished", "运行结束"),
    ("Elapsed time", "耗时"),
    ("Backtest start", "回测开始"),
    ("Backtest end", "回测结束"),
    ("Backtest range", "回测区间"),
    ("Iterations", "迭代次数"),
    ("Total events", "事件总数"),
    ("Total orders", "订单总数"),
    ("Total positions", "持仓总数"),
    ("Starting balance (USDT)", "期初余额 (USDT)"),
    ("Ending balance (USDT)", "期末余额 (USDT)"),
    ("Equity Curve", "权益曲线"),
    ("Drawdown (%)", "回撤（%）"),
    ("Drawdown", "回撤"),
    ("Monthly Returns", "月度收益"),
    ("Returns Distribution", "收益分布"),
    ("Rolling Sharpe Ratio (60-day)", "滚动夏普比率（60日）"),
    ("Yearly Returns", "年度收益"),
    ("Equity", "权益"),
    ("Date", "日期"),
    ("Month", "月份"),
    ("Year", "年份"),
    ("Return (%)", "收益率（%）"),
    ("Frequency", "频次"),
    ("Strategy", "策略"),
    ("days", "天"),
]


def _js_string(value: str) -> str:
    return '"' + value.encode("unicode_escape").decode("ascii").replace('"', '\\"') + '"'


def build_translation_script() -> str:
    pairs = ",\n".join(f"    [{_js_string(src)}, {_js_string(dst)}]" for src, dst in TRANSLATIONS)
    return f"""
<script id="codex-visible-text-translator">
(function () {{
  const translations = [
{pairs}
  ];

  function translateText(value) {{
    let translated = value;
    for (const pair of translations) translated = translated.split(pair[0]).join(pair[1]);
    return translated;
  }}

  function shouldSkip(node) {{
    const parent = node.parentElement;
    return !parent || ["SCRIPT", "STYLE", "NOSCRIPT"].includes(parent.tagName);
  }}

  function translateVisibleText(root) {{
    if (!root) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const nodes = [];
    let node;
    while ((node = walker.nextNode())) {{
      if (!shouldSkip(node)) nodes.push(node);
    }}
    for (const textNode of nodes) {{
      const next = translateText(textNode.nodeValue || "");
      if (next !== textNode.nodeValue) textNode.nodeValue = next;
    }}
    document.title = "Nautilus 回测报告";
  }}

  function run() {{ translateVisibleText(document.body); }}

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run);
  else run();

  window.addEventListener("load", function () {{
    run();
    setTimeout(run, 100);
    setTimeout(run, 1000);
    setTimeout(run, 3000);
  }});
}})();
</script>
"""


def translate_tearsheet(source: Path, output: Path) -> None:
    html = source.read_text(encoding="utf-8")
    marker = '<script id="codex-visible-text-translator">'
    if marker in html:
        raise ValueError(f"{source} already contains the translation script")
    script = build_translation_script()
    if "</body>" in html:
        html = html.replace("</body>", script + "\n</body>", 1)
    else:
        html += "\n" + script
    output.write_text(html, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a Chinese copy of a Nautilus Plotly tearsheet.")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    translate_tearsheet(args.source, args.output)
    print(args.output)


if __name__ == "__main__":
    main()
