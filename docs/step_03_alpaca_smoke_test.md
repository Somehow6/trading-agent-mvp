# Step 3: Alpaca Paper Smoke Test

这一步的目标不是接策略，而是单独确认 Alpaca Paper Trading 能连通。

## 你需要准备

从 Alpaca dashboard 获取 paper trading 凭证：

```env
ALPACA_API_KEY=你的 paper API key
ALPACA_SECRET_KEY=你的 paper secret key
ALPACA_BASE_URL=https://paper-api.alpaca.markets
```

注意：

- `https://paper-api.alpaca.markets/v2` 是 endpoint，不是 API key。
- 如果你复制到了 `/v2`，当前代码会自动归一化成 SDK 需要的 base URL。
- 第一版只使用 paper trading，不提供 live auto trading。

## 只读检查

默认命令只读，不会提交订单：

```bash
cd /Users/harrywang/agent_workspace/trading-agent-mvp
source .venv/bin/activate
python -m app.scripts.alpaca_smoke_test
```

它会检查：

1. account summary
2. market clock
3. trading calendar
4. current positions
5. recent orders

## 提交一笔 paper limit order

只有显式传入 `--submit-test-order` 才会提交订单。

示例：

```bash
python -m app.scripts.alpaca_smoke_test \
  --symbol QQQ \
  --side buy \
  --qty 1 \
  --limit-price 300 \
  --submit-test-order \
  --cancel-after-submit
```

建议第一次一定加 `--cancel-after-submit`。

## 为什么 smoke test 先不自动取价格

这一阶段我们只验证 broker API，不混入行情模块。后续 Step 4 会实现 market data provider，再由最新 quote 或 bar 生成可控的 limit price。

## 验收标准

只读检查通过时：

- 能打印账户状态、equity、cash、buying power。
- 能打印 Alpaca market clock。
- 能打印当前持仓和最近订单。

提交订单检查通过时：

- Alpaca dashboard 能看到这笔 paper order。
- 如果传了 `--cancel-after-submit`，订单随后进入 canceled 或 cancel requested 状态。
