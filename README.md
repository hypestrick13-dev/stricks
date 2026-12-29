# Stricks
Player prop research for the NBA, NHL and NFL. It rates every line, records every estimate before the game, and says so when nothing is worth playing.

**Run it on Windows:** double-click `Start Stricks.bat`. Needs Python 3.10 or newer.

| Part | Status |
|---|---|
| Play of the Day and Smart Slips (NBA, NHL) | Working. NFL joins when its props clear 60% in testing |
| NBA, NHL and NFL lines, history, injuries, projections, checks | Working |
| Record keeping, settling, paper bankroll, closing line value | Working |
| Play of the Day record, Ask page | Working |
| NFL prices | Not in the free feed, so NFL props can't qualify |
| PrizePicks, Underdog, Sleeper and other app lines | No free authorized feed |
| Potential assists, rebound chances, routes run, line and coverage grades | Not in free data |
| Travel, coaching changes, foul trouble, blowout risk | Not modeled |
| MLB, WNBA, college | Not built yet |

`engine/` data, model, backtest, record. `web/` the app. `ledger/` the permanent record. `tests/` checks.
Backtest: `python -m engine.backtest history.json`. Tests: `python -m unittest tests.test_engine`, `cd web && npm test`.

Data: ESPN public feeds (DraftKings lines, unofficial), sportsdataverse, nflverse.
