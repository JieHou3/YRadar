# How well do historical asking prices describe a new listing?

[中文](#中文)

Run `python tools/backtest_prices.py` for a deterministic offline example. Python 3.10+ is sufficient. On the synthetic Model Y holdout, the 30-day peer median could quote 285 of 300 first sightings. Here is the tradeoff between error and coverage.

| Estimator | Evaluated | Mean absolute error | Median absolute error | P90 absolute error |
|---|---:|---:|---:|---:|
| Model and year, shared sample | 285 | $1,921.82 | $1,663 | $3,792 |
| Comparable vehicles, shared sample | 285 | $874.57 | $858 | $1,668 |
| Model and year, all vehicles | 300 | $1,921.62 | $1,620 | $4,026 |
| Comparable vehicles with fallback | 300 | $926.74 | $856.25 | $1,713.50 |

The generator makes trim and mileage affect price. This favors a method that uses those fields. The figures test the evaluation procedure and cannot establish real-world accuracy. No model was trained. The label is the first asking price, excluding transport. There are no sale prices.

## Protocol

- Choose one saved search and one model. The example spans 90 UTC dates with 1,800 distinct vehicles. Days 1–60 provide history, days 61–75 are validation, and days 76–90 form the holdout. The splits have 1,200, 300 and 300 first appearances.
- Freeze the comparison pool at midnight UTC each day. Include each vehicle's latest active observation from successful complete scans observed in the preceding 30 days and finished before midnight. Earlier holdout days can inform later ones. This rolling evaluation differs from a single fixed forecast covering all 15 days.
- Only the first sighting of each vehicle can be a target. A previous partial or budget-limited observation also prevents a relist from entering as a new target. The price is withheld during matching. Changing a later price cannot change an earlier prediction.
- Match year, trim, drive, history and mileage within 10,000 miles. Require ten peers. The fallback uses the year median, then the model median. Report abstentions separately. Actual price bands are used only after prediction.
- Compare absolute errors on identical vehicles. The paired bootstrap resamples those vehicles 500 times with a fixed seed. The interval describes sampling variation in this fixture. Correlation across time and changes in market conditions are outside its scope.

## Local evaluation

After collecting desktop history, preselect a **completed** window. For example, run `python tools/backtest_prices.py --local --start 2026-01-01 --model my` or use `--model m3`. The command opens the current search database read-only and prints aggregate results. No credentials, VINs or individual observations are exported. By default only validation metrics are shown locally. Add `--final` once the method is frozen to reveal the holdout. The export summary counts observed days and vehicles with any complete sighting across the full database. This backtest requires consecutive dates and eligible first sightings inside the selected window. The search area and filters limit what the result describes.

The local report withholds accuracy metrics until all 90 days have eligible observations, at least 1,000 vehicles first appear in complete scans and at least 200 of them first appear in the holdout. Passing these checks still requires a review of coverage and selection bias before any training. Never tune against the holdout.

## 中文

执行 `python tools/backtest_prices.py` 可复现上表。合成数据中的价格受配置和里程影响，因此同类车方法有先天优势。这些数字只验证评估流程，不能说明真实市场精度。目标是首次观察到的标价，不含运费。目前没有训练模型。

固定同一搜索、同一车型，按 UTC 日期将 90 天分为 60 天参考期、15 天验证期、15 天留出期。每天零点冻结过去 30 天的可用记录，每辆车取最近一次有效观测。当天其他车和未完成的扫描不会进入当天参考池，较早留出日的已知价格可以用于后续日期。以前出现过的车辆即使重新上架也不会成为新目标。

最后 300 辆中，285 辆有至少 10 辆同类车可供比较。只在这 285 辆上比较时，车型年款中位数的平均绝对误差为 1,921.82 美元，同类车方法为 874.57 美元。其余 15 辆依次回退到年款和车型中位数后，全部 300 辆的平均绝对误差为 926.74 美元。报告还提供按标价分组的误差，以及按车辆配对重采样 500 次得到的误差差值区间。该区间未涵盖市场变化和时间相关性。

积累桌面版历史后，用 `python tools/backtest_prices.py --local --start 2026-01-01 --model my` 选择已结束的窗口，Model 3 使用 `m3`。命令只读当前搜索数据库，仅输出汇总数据。要求 90 天每天均有有效观测、至少 1,000 辆车首次出现于完整扫描、留出期至少 200 辆首次出现。按日导出的统计计算全库的观测天数和参与过完整扫描的车辆，回测要求指定窗口内连续观测且首次出现即符合条件。数量不足时只显示样本情况。默认只报告验证期误差，方法确定后再加 `--final` 查看本地留出期。达标仍须检查选择偏差，不能用留出期反复调参。
