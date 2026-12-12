# Simulator readiness

A simulator can trade the Signal as it stands:

- every ranked Company has a price and a total-return price on the Rebalance Date;
- every holding has prices through the next Rebalance Date, or a recorded Exit;
- Exit information sits only on the last row, where it cannot leak;
- the open items a simulator must handle are listed: delisting returns, index leavers and execution timing.

## Sub-features

- `R1-ranked-companies-have-a-price`: `close_split_adjusted` and `close_with_dividends` exist for every ranked row on its date.
- `R2-holding-period-prices-or-exit`: a ranked Company whose prices stop before the next Rebalance Date must have an Exit recorded. Otherwise its return would vanish silently.
- `R3-exit-only-on-last-row`: `exit_date` and `exit_reason` appear only on each Company's last Panel row.
- `R4-exits-need-a-delisting-return`: counts the ranked Companies that exit within the holding period, by reason. The Panel has no delisting return.
- `R5-index-leavers-mid-period`: counts the ranked Companies that leave the index before the next Rebalance Date (INFO).
- `R6-execution-timing`: the minimum days from the latest filing's Effective Date to the Rebalance Date (INFO).

## How to get to it (user POV)

- The saved Signal (`write_signal`, `data/processed/sp500_pct_issuance_<date>.parquet`) joined to the Panel's prices by `permaticker` and `date`.

## Driving it with audit.py

Preconditions:

- Doctor is healthy.

- **Run.** `.venv/bin/python .claude/skills/verify-pct-shares-issued/scripts/audit.py run --checks simulator`. `R1` to `R3` print `[PASS]`. `R4` WARNs whenever ranked Companies exit mid-period. `R5` and `R6` are INFO.
- **Exit proof.** `R2-holding-period-prices-or-exit.csv` lists each ranked row that stops trading before the next Rebalance Date, with `last_price_date`, `exit_date` and `exit_reason`. Every row needs a reason.
- **Hand-off.** Report the `R4` counts and the `R6` timing rule to whoever builds the simulator.

## Gotchas

- Prices end at the last trade. For acquisitions, book the deal consideration. For `bankrupt` (BBBYQ, CHKAQ and others) and `other`, book the last price or a loss. Ignoring this inflates the returns of the Companies that exit.
- Effective Date can equal the Rebalance Date (`R6` min 0 days), meaning the filing reached the SEC the day before. A value is usable from that day's open, so fill at the Rebalance Date's close or later.
- Hold an index leaver to the next Rebalance Date or its Exit. Selling it on its removal date uses the removal as a signal the strategy did not have on the Rebalance Date.
- `close_with_dividends` is Sharadar's dividend-adjusted close, rescaled whenever a dividend is paid. Use ratios of it for returns, never levels.
