# 第 4 章配对留出派发入口

本包包含 12 个输入，来自 3 个整族，每族 4 个实例。READY.json 保存预算决定前的冻结状态。2026-11-22，新增 80 次预算的批次锁定三个版本后，已派发全部槽位。36 条结果结案后统一完成独立评分。12 个输入及其任务族均已登记为已消费。[本批逐件评分](../../evidence/paired80-20261122/independent-grades.json) · [独立消费审计](custodian/batch80/consumption.json)

预算确认后，维护侧按槽位提供派发凭据。每臂使用相同槽位和同一凭据，目标目录须为新的空路径，模型仅接收该目录中生成的三份任务文件。下例中的 SLOT 为 1 到 12 的整数。

```text
python -B dispatch.py SLOT DESTINATION --permit SLOT_PERMIT
```

[就绪状态](READY.json)

## 最终评分交接

由独立维护侧在 36 个题臂全部结案后统一评分。以下路径均相对宿主运行目录 RUN。启动前用 paired_slot_host.lock_versions 写好 versions.json，并在独立运行记录中保存该文件**原始字节的 SHA-256**。保留每个已派发槽位的 slot-NN/receipt.json 和三个臂的输入目录。派发目录不放交件。

在 RUN/results 下为 01–12 每个槽位分别保存 base、A、B 三条记录。正常交件例如 01-base.json，内容为宿主最终交付的 artifact JSON 对象，不含外层执行日志。对格式错误的实际交件保留原字节。没有交件时写 01-base.missing.json，内容例如 `{"reason":"transport_timeout"}`；同一位置须恰有一种文件。未派发的整个槽位应有三个独立缺件标记。缺失标记与无效交件均计零，每臂分母固定为 12，总分母 36。缺少记录或重复交件会阻止封存，维护侧不会自行补造缺件声明。

```text
python -B seal_results.py RUN --versions-sha256 PRE_RUN_VERSIONS_SHA256
```

命令生成 RUN/results-seal.json，并输出该清单原始字节的 SHA-256。研究侧向维护侧交付完整 RUN 目录、事前记录的版本锁摘要和独立记录的清单摘要。清单包含 36 行，每行含 slot、arm、交件状态、缺件原因、相对路径、交件摘要、派发回执摘要及策略摘要。维护侧核对发行编号、发行版本、输入承诺、派发器摘要、版本锁、每臂输入和交件，再在保管账户运行：

```text
python -B custodian/score_results.py RUN --versions-sha256 PRE_RUN_VERSIONS_SHA256 --seal-sha256 SEALED_MANIFEST_SHA256 --output NEW_GRADES.json
```

NEW_GRADES.json 的 rows 按槽位、臂记录 status（submitted、missing、invalid）、passed、原件 sha256 及 fields 中 decision、amount、evidence 的布尔判定。可解析对象的字段错误按字段记分；三个字段全对才计完整通过。arms 给出各臂 denominator、passed、missing、invalid；overall 给出 36 个题臂的完整通过数。输出保留发行号、版本、版本锁和封存摘要，评分参考由维护侧保存。

[本次评分接口冻结摘要](SCORING_INTERFACE.json)。现有开发夹具可用 `python -B custodian/check_handoff.py` 离线验证全链路。

