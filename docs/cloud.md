# Synthetic event processing lab

[中文](#中文)

This optional AWS SAM prototype replays the same comparison algorithm as the browser demo. The offline tests use a fake S3 client. No live AWS deployment or cost estimate has been verified. The desktop monitor and Pages have no dependency on this lab.

```mermaid
flowchart LR
    A[300 synthetic listings] --> B[(S3 incoming)]
    B --> C[Lambda validation]
    C --> D[Day claim]
    D --> E[(S3 reports)]
    C -. failure after retry .-> F[SQS]
    C -. counts and duration .-> G[CloudWatch]
```

## Local run

From the repository root, run `python tools/cloud_replay.py` and `python -m unittest discover -s tests -p test_cloud.py`. The first command builds `cloud/dist/worker.zip` using a file allowlist and generates JSONL examples in the same ignored directory. It processes two days in reverse order with a duplicate delivery. Install cfn-lint separately for `cfn-lint cloud/template.yaml`. The Lambda runtime supplies the AWS SDK. No account is needed for the local run.

Each file starts with a versioned manifest. The worker checks size, date, SHA-256 and exact bytes against a regenerated fixture. Private desktop exports are incompatible. The simulated day labels a snapshot of the US demo population. It does not model real market movements. A conditional day claim rejects conflicts. Each immutable report key contains its day, input digest and method version. Retrying after a failed report write resumes from the claim. Repeated events verify the existing object. Reports never trigger another run.

## Before any deployment

Use an isolated account and review pricing, regional availability, budget alerts, IAM and the full change set. Charges are possible. There is no automatic deployment. Package only the generated archive. Supply a unique private bucket name. The template accepts object-created events only under `incoming/` with the JSONL suffix. Create input objects conditionally using their generated filenames. Use only generated fixtures. Inspect logs and the failure queue before replaying a failed batch. Empty the lab bucket, remove the stack and packaging objects, then verify log groups, queue, storage and billing. The private failure queue can retain original event metadata including object names and source addresses for four days. Limit access to the queue. Lifecycle expiration limits the deduplication window. This lab has no permanent retention guarantee.

## 中文

这是可选的 AWS SAM 原型，与网页共享统计逻辑。实际验证使用本地模拟 S3 和模板检查器，未在 AWS 部署，也未验证费用。桌面与网页独立运行。

在仓库根目录执行上面两条 Python 命令即可构建白名单压缩包并运行测试。输入第一行为版本清单，之后是 300 条合成车源。处理程序重新生成样例并逐字节核对，拒绝本机导出数据。日期仅标识模拟快照，不能用来推断真实市场趋势。按日登记输入摘要，拒绝同日冲突，写入中断后可重试。报告路径包含日期、摘要与算法版本。失败队列可能保留包含对象名和来源地址的原始事件四天，应限制访问。对象过期后去重记录也会失效。

部署前应单独核对账号、区域、预算、权限和变更集。云资源可能收费。只允许使用生成的样例，按文件名有条件地新建输入对象。检查失败队列和日志后再回放。演练结束后清空专用存储桶，删除栈及打包对象，复核日志组、队列、存储与账单。
