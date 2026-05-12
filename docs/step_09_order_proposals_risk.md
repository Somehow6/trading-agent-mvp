# Step 9: Order Proposals + Risk Decisions

这一步把策略目标仓位转换成订单建议，并用确定性风控审核。

当前仍然不会提交 Alpaca 订单。

## 当前能力

已经实现：

- `PortfolioEngine`：把目标仓位转换成订单建议。
- `RiskEngine`：审核订单建议。
- `OrderProposalRepository`：保存订单建议。
- `RiskDecisionRepository`：保存风控结果。
- `ProposalRiskJob`：串起 research/signals、账户信息、持仓、订单建议和风控。

## 流程

```text
ResearchSignalJob
  -> target positions
  -> Alpaca account equity
  -> Alpaca current positions
  -> PortfolioEngine builds order proposals
  -> RiskEngine approves/rejects
  -> save order_proposals
  -> save risk_decisions
```

## 默认风控参数

`.env` 默认：

```env
MAX_SINGLE_ORDER_NOTIONAL=50000
MIN_ORDER_NOTIONAL=100
MAX_SYMBOL_WEIGHT=0.8
ALLOW_MARKET_ORDERS=false
```

所以如果策略生成 `QQQ target_weight=0.4`，在 100,000 USD paper account 上会产生约 40,000 USD 的买入建议，默认会通过风控。

## Smoke Test

PostgreSQL 版本：

```bash
cd /Users/harrywang/agent_workspace/trading-agent-mvp
source .venv/bin/activate
python -m app.scripts.proposal_risk_job_smoke_test
```

SQLite 临时验证：

```bash
python -m app.scripts.proposal_risk_job_smoke_test \
  --sqlite-path /tmp/trading_agent_proposal_risk.sqlite
```

## 验收标准

输出中应该看到：

```json
{
  "saved": {
    "order_proposals": 1,
    "risk_decisions": 1
  },
  "order_proposals": [
    {
      "symbol": "QQQ",
      "side": "buy",
      "notional": 40000.0,
      "status": "rejected"
    }
  ],
  "risk_decisions": [
    {
      "approved": false,
      "rules_triggered": ["max_single_order_notional"]
    }
  ]
}
```

## 下一步

下一步是实现幂等订单管理：

```text
approved proposals
  -> client_order_id
  -> DB order intent
  -> submit Alpaca Paper
  -> update order status
```

但在进入 paper auto 前，建议先把 `MAX_SINGLE_ORDER_NOTIONAL` 调到一个很小的值并手动确认。
