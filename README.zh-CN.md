# YRadar

![YRadar 横幅](assets/yradar-banner.svg)

**Tesla 官方二手 Model Y + Model 3 的实时配置情报与提醒工具。**

[**在线体验**](https://jiehou3.github.io/YRadar/) · [English README](README.md) · [购车指南](docs/buyers-guide.zh-CN.md) · [筛选与证据规则](docs/filters.zh-CN.md) · [参与贡献](CONTRIBUTING.md)

YRadar 定时查看 Tesla 官方二手库存，把车辆页面证据和按车型区分的 VIN 推断合并，保存变化，并在扫描结束后通知。Model Y 的硬件分析目前更深入；Model 3 也支持监控，但不会套用 Model Y 的 2023 流水号规则。

它的私人前身曾帮助作者买到心仪车辆。公开包不含成交 VIN、具体车源、价格、地点、浏览器资料、数据库、日志或密钥。

## 免安装体验

试试把含运费预算设为 32,000 美元，勾选两辆车对比，再回放降价提醒。演示使用 300 条合成车源，无需登录或提供通知凭据。实际库存监控与 Telegram 提醒请使用桌面版。

本地运行需要 Python 3.10+ 和 Node 24。在 `web` 目录依次执行 `npm ci --ignore-scripts`、`npm run build` 和 `npm run preview`，打开输出中带 `/YRadar/` 的地址。浏览器测试使用 `npx playwright install chromium --only-shell` 和 `npm test`。

## 核心能力

| | 能力 |
|---|---|
| 🛰️ | **可调扫描与可靠提醒。** 默认每 15 分钟扫描；扫描结束后可通过 Telegram 或控制台报告新增、降价、重新出现和不再列出的车辆。 |
| 🧾 | **页面证据 + VIN 分析。** 字段保留来源，VIN 启发式补充年款及可能的硬件、灯光、轮毂和座椅；冲突时以页面证据优先。 |
| 🛡️ | **403 恢复。** 403 / Access Denied 会触发退避重试；不完整扫描不会把全站误判为下架。这不保证自动适应 Tesla 未来所有改版。 |
| 🚚 | **运费估算且保留未知。** 优先使用 Tesla 直接运费，否则按 Tesla 里程档估算；可分开显示或并入估算总价。未知不会被当成免费。 |
| 📍 | **直线距离。** 内置南加州城市坐标，计算到目标坐标的大圆距离；不是驾驶距离。`92092` 只是示例邮编。 |

![扫描 Tesla 官方二手库存，分析车源配置，再发送车源变化提醒。扫描不完整时保护已有记录并重试。](assets/flow-overview.zh-CN.svg)

## 这辆二手车比同类车便宜多少？

桌面监控使用同一搜索过去 30 天观察到的标价，每辆可比车只取最后一次符合条件的记录，重新上架不重复计数。车型、年款、配置、驱动和车况记录须一致，里程差不超过 10,000 英里。未知车况单独比较。搜索范围和预算上限可能使样本偏低，历史样本也可能已下架。配置名称未必能区分年中硬件变化。

满 10 辆后，桌面详情与 Telegram 提醒显示相对中位数的价差。分析模块还计算线性插值四分位数，满 30 辆再计算严格低于目标价的样本占比。合成示例中，18 辆同类车的标价中位数为 32,800 美元，目标车标价 31,200 美元，低 1,600 美元（4.9%），加上 500 美元运费报价后预算合计 31,700 美元。这项统计仅描述挂牌价，不能预测成交价。提醒使用此前成功扫描的记录，比价失败时仍发送原提醒。

## 桌面应用

![桌面演示展示筛选条件、两条虚构匹配结果和 Model Y 的硬件判断依据](assets/desktop-preview.png)

按下面的步骤安装依赖后运行 `python desktop.py`。Windows 也可双击 `desktop.bat`。首次打开会看到虚构车源。选择车型、预算、里程、内饰和必选配置后，点击 **Preview with sample cars** 预览匹配结果。点选车源可查看运费、距离、轮毂，以及 HW4 和矩阵大灯的判断依据。

在 **Location & alerts** 填写美国 ZIP 和州，点击 **Open setup browser** 确认 Tesla 页面可正常打开。关闭该 Chrome 窗口，点击 **Start live monitoring** 开始监控。提醒会显示在窗口里。如需手机推送，选择 **Telegram + window** 并填写自己的机器人令牌和聊天 ID，也可沿用本地 `.env` 凭据。窗口内填写的凭据仅用于本次运行。监控时保持窗口打开，点击 **Stop monitoring** 会在当前扫描结束后停止。

桌面版用同一个预算匹配所选车型和配置。开启含运费预算后，未知运费的车源可保留待确认，也可排除。不同搜索条件的库存记录和待发提醒分别保存在 `.yradar-local/`。示例 ZIP 以外的用户可填写起点经纬度启用距离估算。在线扫描需要本机 Chrome，Linux 桌面还需安装 Tkinter（通常为 `python3-tk`）。

**扫描覆盖情况**按车型显示在列表上方。分页不完整、预算截断或总数未知时，已取得的有效车源仍可触发提醒，缺失车辆保留上次观察记录。Confirmed empty 表示 Tesla 对该搜索明确返回零条。匹配列表为空也可能是因为筛选条件排除了所有已观察车辆。

### 新车与演示车（实验功能）

在 **Criteria** 中选择 **New & Demo (experimental)**，设置现金价上限，并关闭二手车的干净历史与含调运费筛选。点 **Preview with sample cars** 可以先用虚构车源体验。填好美国 ZIP 后，点 **Start live monitoring** 监控新出现的车源和现金价变化。提醒显示在窗口，也可发到 Telegram。年份和里程以 Tesla 返回的数据为准，缺失时显示未知。

每轮扫描用 Chrome 打开 Tesla 官方页面，读取每款车型首次匹配的库存响应，并保留最后观察到的车源。响应同时给出空列表和明确的零条总数时，才显示零库存。遇到访问受阻、超时或字段无法识别，会把本轮标为未完成。价格按库存返回的现金价计算，额外费用以 Tesla 结算页面为准。

2026 年 11 月 25 日，手动打开了美国 Model Y 和 Model 3 新车库存页，当时在所查区域均没有显示车源。自动解析和提醒已用合成车源测试。首次取得含实际车源的实时响应仍待验证。

### 复现仪表盘样例

执行 `python tools/build_demo.py --seed 42 --out dist/demo.json` 生成 300 辆虚构车辆的 90 天库存记录。第一辆 Model Y 降价 700 美元后，含运费价格首次进入 32,000 美元预算。[数据格式](contracts/dashboard-v1.schema.json)

## 快速开始

需要 Python 3.10+ 和 Google Chrome。

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

把 `.env.example` 复制为 `.env` 并编辑。示例使用 `92092`；距离和运费估算还需要坐标。

```bash
python monitor.py --demo    # 离线合成通知；不用浏览器、网络、密钥或用户数据库
python monitor.py           # 单次实时扫描
python monitor.py --loop    # 持续扫描
python monitor.py --review  # 发送当前摘要
```

第一次实时扫描前运行 `python warmup_tesla.py`：在弹出的系统 Chrome 中确认 Tesla 二手库存能正常显示；如遇挑战，手动完成；随后关闭该 Chrome，让 Cookie 保存在 YRadar 的独立资料目录，再启动监控。YRadar 通过 Playwright 连接本机 Google Chrome，不使用 Playwright 下载的 Chromium。

Windows 运行 `start.bat`；macOS/Linux 可直接运行 `bash start.sh`，或先执行一次 `chmod +x start.sh` 再用 `./start.sh`。

当前默认分档按车辆标价判断。各档都是独立的提醒入口，因此 YRadar 并非只推送白内饰：

| 分档 | 默认规则 | 标价上限 |
|---|---|---:|
| Watch | Long Range AWD + White Interior + 观察到的 Clean 状态 | $38,000 |
| Focus | Long Range AWD + HW4 信号 | $33,000 |
| HW4 | 其他有 HW4 信号的车辆 | $32,000 |
| Base | 其他/非 HW4 候选，保留用于比较 | $32,000 |

这些是当前实现默认值，不是购买建议；请按所在地和预算修改环境变量。

`PRICE_DISPLAY_MODE=net_plus_fee` 分开显示运费；`total` 合并标价与已知/估算运费。它不是完整落地价，不包括税、注册、订单费、保险或贷款费用。

## VIN 结论边界

- VIN 第 10 位 `S` 表示 2025 年款，**不能仅凭这一位确认** HW4 或矩阵大灯。
- 对 2023 Austin Model Y、`PA160000` 以下车辆，作者购车观察认为仍约有 20% 配有矩阵大灯。它不是经统计验证的总体概率，也不会成为硬过滤条件。
- Model Y 的 2023 阈值不能套到 Model 3。
- 照片、页面配置、维修资料和实车检查应覆盖 VIN 启发式推断。

完整表格见[筛选与证据规则](docs/filters.zh-CN.md)。

存储、不完整扫描保护、证据优先级和通知设计见[架构说明](docs/architecture.zh-CN.md)。

[提醒可靠性、故障回放和批量提交实测](docs/reliability.md#中文)

## 积累库存历史后，桌面列表还快吗？

桌面端用 Tkinter 展示当前匹配的车，SQLite 则保留历史车源和待发的 Telegram 提醒。即使已经积累了十万条记录，买家打开列表时关心的仍是在售车辆及其价格顺序。基准工具用桌面版实际执行的 SQL 测量这一步，可以自行调整在售比例；另一个实验测量保存 100 辆车的价格变化时，逐辆提交和整批提交各需要多久。[实验结果与复跑方法](docs/sqlite-benchmark.md#中文摘要)

[可选 AWS SAM 实验](docs/cloud.md#中文) · 使用 Lambda 压缩包和模拟存储在本机验证 S3 条件写入、重复投递和乱序事件。

[复现 90 天标价回测](docs/backtest.md#中文)，对比合成或本机历史上的误差与覆盖率。

## 本机历史导出

桌面版点击 **Search history → Refresh history**，即可离线查看当前筛选条件对应的近 30 天扫描情况。失败、不完整和预算截断分别计数。车辆数和运费缺失率只使用完整扫描，零美元报价属于已知运费。修改搜索条件可能会切换到另一个本机数据库。

运行过桌面监控后，可用 `python tools/export_day.py 2026-06-30` 导出指定 UTC 日期的数据。程序在当前搜索的 `.yradar-local` 目录中生成 JSONL 文件，输出行数、SHA-256 校验值和按车型汇总的历史数据量。成功观测保留覆盖范围标记。相同搜索使用同一密钥生成跨日稳定的车辆代号。导出文件与 `export.key` 均应保密。

初步门槛按车型统计完整扫描中的二手车，要求至少 90 个观测日、1,000 辆车，且最近 15 个观测日至少首次观察到 200 辆。达到数量门槛后仍需评估数据质量和样本偏差。软件目前只提供统计比较。

## 默认关注条件

内置条件只是可编辑起点：**Long Range AWD / White Interior / Clean**，2023 年款起，里程不超过 75,000 英里。`Clean` 只表示 YRadar 观察到的 Tesla 查询/字段没有报告事故或维修状态；它不是车况、产权或无历史损伤的证明。

## 范围与声明

本项目只检索 **Tesla 官方 Model Y 和 Model 3 库存**。请使用合理扫描间隔并遵守 Tesla 适用条款与访问控制。页面和接口随时可能变化。

YRadar 是非官方个人研究工具，与 Tesla 无关联。硬件判断、运费估算、库存状态和购车经验都可能不完整或过时，请自行核验车辆与购买条件。

准备公开包时未进行 Tesla 实时联网验证。请先运行 `python monitor.py --demo`，再在本机完成浏览器预热并验证实时扫描。

MIT 许可证见 [LICENSE](LICENSE)；坐标归属见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)；安全问题见 [SECURITY.md](SECURITY.md)。

用 `ALERT_TIERS=favorite,focus,hw4,other` 选择提醒分组；只填写 `favorite` 可仅关注白内饰条件。`BASE_MAX_PRICE=32000` 控制普通候选价位。加州以外请填写 `TESLA_REGION` 与 ZIP，并提供两项坐标用于距离估算；坐标留空时，仅 ZIP 92092 使用内置示例坐标。
