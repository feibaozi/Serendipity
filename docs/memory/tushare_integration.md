# Tushare ????

?????2026-08-04

## ???????

- Tushare Pro ???15000?
- ????????100 ??
- ????????????????????????????????????????????????????????????????

## ????

- ???? Tushare ?????? SDK?????? requests ?????
- ??????? TUSHARE_TOKEN???? token ??????????????
- ?????????? ts.set_token(token)?pro = ts.pro_api(token)???? pro._DataApi__http_url = TUSHARE_API_URL?
- ?????? ts.pro_bar ?????? api=pro?
- ???????? TUSHARE_API_URL ?????????? https://fastapic.stockai888.top????????????

## ????

- V2 ??????v2/backend/app/data_sources/tushare_client.py?
- V2 ??????????? SDK ??????
- ths_member ?? ths_index ???????? *.TI ???????? ths_member(ts_code=...)?
- ??????????????????????????????????????????
- ?? TushareFetcher ????????????? SDK ????

## ????

- ???????????????????? token?
- ??????????? token?
- ??????????????????????????????????????

- 2026-08-04 verification: the configured proxy returned HTTP 401 with a token parsing error for standard SDK requests; the same token successfully returned historical daily rows through the SDK default endpoint `http://api.waditu.com/dataapi`.
- Runtime policy: keep `TUSHARE_API_URL` proxy-first, use `TUSHARE_FALLBACK_API_URL=http://api.waditu.com/dataapi` when the proxy returns an empty/failed result, and record the active source in logs. Never store the token in this memory file.
- Strict provider-doc test: removing TUSHARE_TOKEN from the process and using ts.set_token(token) plus ts.pro_api() with an isolated tk.csv still produced an empty proxy result; the same client returned 7 daily rows via http://api.waditu.com/dataapi.
- Provider-token verification: the sample proxy-admin token (not stored) returned index_weight rows, ths_index rows, ths_member rows, and stock_st rows through the documented proxy SDK setup. The project .env currently contains a different official Tushare token; proxy and official tokens must be treated as separate credentials.

## 2026-08-31 repair record

- Historical state repair used the shared V2 Tushare client; credentials remain in `.env` and are never stored in project memory.
- `suspend_d` must use an exact date range (`start_date` and `end_date` equal to the observation date). A single `trade_date` query can omit provider events for some dates.
- State reconstruction distinguishes same-day S/R plus a daily quote, same-day S/R without a daily quote, explicit non-zero intraday timing, and zero-length timing such as `09:30-09:30`.
- A delisted `D` row is validated by listing boundaries and does not require active suspension fields.
- After the rerun, `BACKTEST_A` has 482/482 strictly verified dates and all materialized historical state rows are `verified`.
- Two `ths_member` sector codes and 63 `ths_daily` sector codes still have no Tushare observations. They remain explicit source-capability gaps; synthetic rows are forbidden.

## 2026-10-03 current route audit

- `https://fastapic.stockai888.top` passed a direct `trade_cal` probe with the current project credential.
- `http://api.waditu.com/dataapi` was reachable but rejected the same credential as invalid. A proxy credential must not be reused as an official Tushare credential.
- The shared clients now enable the official fallback only when `TUSHARE_OFFICIAL_TOKEN` is explicitly configured. Until then, the working proxy remains the active route and the invalid official route is skipped.

## 2026-10-03 runtime fallback validation

- The V2 daily universe update now uses existing `stock_basic_v2` rows when an upstream `stock_basic` read fails but local master data is available. The stage is recorded as `degraded` with `local_cached_fallback`; an empty local master still fails strictly.
- A real single-day run for `2026-09-30` wrote 5,910 cached master rows through this path after the Tushare route returned no usable source.
- After restarting the backend, a full daily-closeout retry passed the Tushare universe stage. The remaining closeout blocker was a Choice sector-membership timeout, not the Tushare route.
- There is still no valid second live Tushare credential in the project: the proxy route can become temporarily unavailable and the WADITU route rejects the proxy credential. A true official failover requires a separate `TUSHARE_OFFICIAL_TOKEN`.
