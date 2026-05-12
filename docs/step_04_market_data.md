# Step 4: Alpaca Market Data

这一步实现第一版行情数据入口。

## 当前能力

`app/data/alpaca_market_data.py` 提供：

- 拉取美股日线 bar。
- 默认使用 Alpaca `iex` feed。
- 计算每个 symbol 的基础特征：
  - `last_close`
  - `ma_50`
  - `ma_200`
  - `return_20d`
  - `return_60d`
  - `volatility_20d`
  - `last_bar_ts`

## 环境变量

```env
ALPACA_API_KEY=你的 paper API key
ALPACA_SECRET_KEY=你的 paper secret key
ALPACA_DATA_FEED=iex
WATCHLIST=SPY,QQQ,AAPL,MSFT,NVDA
```

MVP 先用 `iex`。如果之后订阅 SIP 数据，可以改成：

```env
ALPACA_DATA_FEED=sip
```

## Smoke Test

```bash
cd /Users/harrywang/agent_workspace/trading-agent-mvp
source .venv/bin/activate
python -m app.scripts.market_data_smoke_test --show-bars
```

指定 symbol：

```bash
python -m app.scripts.market_data_smoke_test --symbols SPY,QQQ --days 260
```

## 验收标准

输出中应该包含：

```json
{
  "snapshot": {
    "SPY": {
      "last_close": 0.0,
      "ma_50": 0.0,
      "ma_200": 0.0,
      "return_20d": 0.0,
      "return_60d": 0.0,
      "volatility_20d": 0.0
    }
  }
}
```

如果某个 symbol 少于 200 根日线，snapshot 会跳过它。
