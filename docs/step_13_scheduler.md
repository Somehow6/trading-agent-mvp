# Step 13: APScheduler

这一步把手动脚本串成可长期运行的调度器。

## 当前调度

使用 `TIMEZONE=America/New_York`。

| Job | 时间 |
|---|---|
| `reconciliation` | 周一到周五 10:20、11:20、12:20、13:20、14:20、15:20、16:20 ET |
| `daily_report` | 周一到周五 16:30 ET |

`daily_report` 不是只从旧上下文写一篇报告，而是执行日报流水线：先跑 research cycle，再抓本批次正文，最后生成日报。

默认调度不再自动运行 `paper_execution`。纸面下单仍可通过脚本或 Dashboard 手动触发；如果要把它加入 cron，需要显式修改 `DEFAULT_JOB_SPECS`，并确认 `TRADING_MODE=paper_auto`、Kill Switch 和开盘校验。

## 查看计划

```bash
python -m app.scripts.scheduler_app list
```

## 单次执行

```bash
python -m app.scripts.scheduler_app once --job reconciliation
python -m app.scripts.scheduler_app once --job daily_report
python -m app.scripts.scheduler_app once --job paper_execution
```

`paper_execution` 是手动触发项，会提交 Alpaca Paper order，但会先经过 P0 执行守卫：

- `TRADING_MODE=paper_auto`
- Kill Switch 已开启
- Alpaca market clock 显示已开盘
- Alpaca account 未被限制交易

## 启动长期调度

```bash
python -m app.scripts.scheduler_app start
```

这个命令会阻塞当前终端。后续部署到服务器时，可以把它放到 Docker service 或 systemd。

## 已补充

P0 阶段已经补充：

- `paper_execution` 交易时段检查。
- Dashboard Kill Switch。
- 对账任务盘中同步订单和持仓。

后续建议：

- 给 scheduler 进程本身加 PostgreSQL advisory lock，避免多实例重复启动同一套 cron。
- 把 report/alert 发送到邮件或 Slack。
