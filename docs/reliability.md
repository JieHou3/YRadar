# When will my alert arrive?

[中文](#中文)

Desktop shows the last complete scan per model. A partial scan cannot refresh this timestamp. After two configured intervals the timestamp is marked stale. A missing vehicle during a blocked or partial scan is not evidence of a sale.

## Fault replay

The following synthetic runs used Windows, Python 3.13.12, SQLite 3.50.4 and monitor revision `1925b10`. One active target, 100 historical peers and 15-minute virtual ticks. Each 10-tick cycle includes a blocked scan, two partial scans, a duplicate row, two price drops, and one delivery timeout. SQLite commits and the monitor run locally. The source and recipient are simulated. Local configuration is still loaded.

| Prior observations | Comparison | Full scan P50 / P95 (ms) | Immediate receipt P50 / P95 (ms) |
|---:|---|---:|---:|
| 10,000 | on | 49.45 / 79.50 | 38.21 / 60.91 |
| 100,000 | off | 44.89 / 58.50 | 34.34 / 38.59 |
| 100,000 | on | 48.68 / 74.84 | 38.44 / 53.55 |

Each row is one 1,000-scan run. Each produced all 201 expected events with no extra events, false removals, missing receipts or duplicate receipts. All 100 injected timeouts recovered. Immediate latency measures 101 events from scan start to the receiver callback, excluding retry delivery and persistence of the acknowledgement. Scan latency includes failed scans. The figures vary with disk and host load. They exclude Tesla discovery time and Telegram network delivery. Default polling is 15 minutes.

A separate 100-scan run delivered 21 distinct events. Losing acknowledgements after receipt produced 10 duplicate receipts from 10 retries. The outbox protects local transitions. A recipient that needs exactly one effect must deduplicate by event key.

## Transaction size

Five trials per size rotated the order of 100 synthetic inserts. Each write includes vehicle state, listing version, observation and queued alert. Each trial also forced a duplicate observation and checked rollback across all four tables. A second connection counted visible alerts after the first commit.

| Rows per transaction | First visible (ms) | Total (ms) | Rows/s | Max BEGIN (ms) |
|---:|---:|---:|---:|---:|
| 1 | 8.860 | 930.166 | 108 | 0.248 |
| 10 | 10.766 | 103.096 | 970 | 0.180 |
| 25 | 9.704 | 44.616 | 2,241 | 0.141 |
| 100 | 14.461 | 14.462 | 6,915 | 0.044 |

Column medians use a reused writer connection with no competing writer and skip the production duplicate pre-check. BEGIN measures uncontended acquisition. First visibility includes the reader query. Larger batches reduced commit overhead but delayed the first visible event in this experiment. Live processing continues to commit each car separately. Visibility is distinct from notification dispatch at the end of a scan.

## Reproduce

Run from the repository root after installing the desktop dependencies. JSON output includes raw timings.

```sh
python tools/replay_inventory.py --history 10000
python tools/replay_inventory.py --history 100000 --no-analysis
python tools/replay_inventory.py --history 100000
python tools/replay_inventory.py --rounds 100 --lose-ack
python tools/benchmark_alerts.py
```

## 中文

桌面按车型显示最近一次完整扫描时间。部分扫描不刷新这个时间，超过两个设定周期会标记过期。缺失记录不能证明车辆已售出。

上表在 Windows 上用真实监控逻辑和 SQLite 回放合成输入。每轮观察一辆目标车，预置历史来自 100 辆同类车。每组 1,000 次扫描包含拦截、部分结果、重复行、降价与 100 次发送超时。每组 201 个预期事件均成功入队，未发现误下架、漏收或重复接收。即时接收延迟仅统计 101 次无需重试的事件，从本地扫描开始计到模拟接收端回调，不包含等待下一次扫描的时间和 Telegram 网络传输。默认每 15 分钟扫描一次。每个规模只运行一组，磁盘负载也会影响结果。

另外模拟了 100 次扫描中的确认丢失。接收端收到 21 个独立事件，10 次确认丢失导致 10 次重复接收。需要严格去重的接收端应按事件键处理。

第二张表比较 100 辆合成车辆的完整写入，每个批量大小报告五轮中位数。每轮还验证重复观测导致四张表同步回滚。实验复用同一写连接，没有竞争写入者。批量越大，提交开销通常越小，但整批提交推迟了首条事件对另一个连接可见的时间。实际监控仍逐车提交，扫描处理结束后再尝试发送。上方命令可输出原始计时数据。
