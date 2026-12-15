# Beazley Plc: valuation-date price investigation

| | |
|---|---|
| Holding | Beazley Plc, ordinary shares of 5p (H057, printed page 24) |
| Identifiers | ISIN GB00BYQ0JC66 · SEDOL BYQ0JC6 · TIDM BEZ · MIC XLON · LEI 213800VTOMUWD41GIT12 · Yahoo BEZ.L |
| Quantity | 225,735 shares |
| Reported market value | EUR 3,372,848.80 (1.01% of NAV) |
| Fund closing rate (note 2 k) | 0.8613518 GBP per EUR |
| Report-implied price | 3,372,848.80 × 0.8613518 / 225,735 = **12.8700 GBP (1,287.00p)**. This is the item under test. It is never evidence. |
| Valuation date | Tuesday 30 June 2026 (a normal LSE trading day) |
| Status | **Open, severity LOW.** Not independently priced from the primary source. A reliability-tested secondary source agrees, and prices traded that day bound the possible error well below the clearly-trivial threshold. |

## 1. Why the primary source has no price

On 30 June 2026 Beazley was listed and trading normally. The primary source (Yahoo Finance) has no history for June 2026
because the line was cancelled from the LSE in October 2026 after Zurich Insurance Group's takeover. Yahoo still returns the
symbol's metadata (`BEAZLEY PLC ORD 5P`, GBp, LSE), but that metadata gives a first trade date of 17 July 2026. The history
request for the valuation window fails (`yfinance` error `KeyError: 'tradingPeriods'`). The only history Yahoo still holds is a
single row dated 1 October 2026 (`data/raw/market/yahoo_metadata.csv`).

### Acquisition and delisting timeline

Each date comes from a primary RNS announcement. The register is `data/reference/corporate_events.csv`.

| Date | Event | Source |
|---|---|---|
| 16 Jan 2026 | Last undisturbed close before the offer period: 820p | Rule 2.7 announcement |
| 02 Mar 2026 | Rule 2.7 announcement: recommended cash offer by Zurich, 1,310p cash plus a 25p Permitted Dividend (total value 1,335p) | [RNS 9454285](https://www.investegate.co.uk/announcement/rns/beazley--bez/recommended-cash-offer-for-beazley-plc/9454285) |
| 26 Mar 2026 | Scheme Document published | [RNS 9785424](https://www.investegate.co.uk/announcement/rns/beazley--bez/court-sanction-of-scheme/9785424) |
| 22 Apr 2026 | Court Meeting and General Meeting approve the scheme | RNS 9785424 |
| **30 Jun 2026** | **Valuation date: shares trading; offer pending regulatory conditions** | n/a |
| 14 Sep 2026 | Regulatory conditions satisfied | RNS 9785424 |
| 22 Sep 2026 | Court sanctions the scheme | RNS 9785424 |
| 30 Sep 2026 | Last day of dealings; Scheme Record Time 6.00 p.m. | RNS 9785424 |
| 01 Oct 2026 | Scheme effective; dealings suspended by 7.30 a.m. | [RNS 9800159](https://www.investegate.co.uk/announcement/rns/beazley--bez/scheme-of-arrangement-becomes-effective/9800159) |
| 02 Oct 2026 | Admission to trading cancelled, 08:00 (LSE notice: SEDOL, LEI) | [RNS 9803836](https://www.investegate.co.uk/announcement/rns/beazley--bez/cancellation-beazley-plc/9803836) |
| 15 Oct 2026 | Latest settlement of the consideration | RNS 9800159 |

On the valuation date the shares traded as a merger-arbitrage position. The fund price of 1,287p sits 1.8% below the 1,310p cash
consideration, which fits a pending offer that still needed regulatory clearance. The pipeline uses the offer price only as a
reasonableness check (`offer_test_result = CORROBORATED`). It is not evidence of the valuation-date price.

## 2. Sources investigated

| Source | Type | Result | Used as |
|---|---|---|---|
| Yahoo Finance `BEZ.L` | Primary vendor | Metadata only; no history (line cancelled) | n/a, `NOT_VERIFIED` |
| Yahoo `BZ6.F`, `8BZ.F` | Alternative listings | Rejected: prices (≈ €5.14, ≈ €0.75) are inconsistent with Beazley, so these are different instruments | n/a |
| Yahoo search API | Identifier lookup | No result for Beazley | n/a |
| Stooq | Free EOD vendor | Connection reset; JavaScript challenge | Not usable |
| londonstockexchange.com | Exchange website | Instrument page is a JavaScript shell. Prices come from `apidata.londonstockexchange.com`, which this environment cannot reach | Not tested |
| zurich.com | Acquirer website | Bot protection (Incapsula) | Not usable. The same announcements were read on RNS |
| **LiveCharts** end-of-day history | **Secondary vendor** | 30/06/2026: O 1,285.50 · H 1,287.00 · L 1,285.50 · **C 1,287.00p** · volume 1,070,010; not a carry-forward | Secondary close |
| LiveCharts, 14 other LSE holdings | Reliability test | **13/13 agree with the primary source** (max 0.0003 bp); Shell not covered | Vendor reliability |
| **Takeover Code Form 8 disclosures** (RNS via Investegate) | Prices actually traded | 54 disclosures published 1 to 3 July were indexed. **16 disclose dealings on 30 June** (15 disclosers, 148 dealing lines, Forms 8.3, 8.5 and 8 (DD) incl. Zurich) | Range bound |
| Bloomberg / LSEG / Datastream | Licensed terminals | Not available to this project | See section 4 |

### Form 8 dealing disclosures

Under Rule 8 of the Takeover Code, anyone holding 1% or more (Form 8.3), exempt principal traders (Form 8.5) and the offeror
(Form 8 (DD)) must publish every dealing by 3.30 p.m. on the next business day. These are prices actually dealt, published by
people independent of the fund. The pipeline downloads each disclosure (`data/raw/evidence/rns/`, SHA-256 in the manifest).
It parses the dealing date, side, quantity and price, normalises the unit (pence or pounds, taken from the price or the column
header), and keeps only disclosures whose dealing date is 30 June 2026.

Excluded with reasons (`data/raw/evidence/dealing_disclosures_index.csv`):
- 16 disclosures dealing on 1 July
- 18 dealing on 2 July
- 1 dealing on 3 July
- 1 UBS replacement disclosure dealing on 29 June
- 2 disclosures (Qube, Millennium) of derivatives only

| Measure | Value |
|---|---|
| Lowest price dealt | 12.8536 GBP |
| Highest price dealt | 12.8725 GBP |
| VWAP of single-price lines | 12.8625 GBP |
| Fund-implied price | 12.8700 GBP, **inside the range** |
| Misstatement if the true price were the range low / high | **EUR −4,297.88 / +655.25** |
| Clearly-trivial threshold | EUR 83,644.46 |

## 3. Conclusion

| Test | Result |
|---|---|
| Primary source (Yahoo) | **NOT_VERIFIED**: no data. Headline coverage stays **98.95% (70 of 71 holdings)** |
| Secondary vendor close vs fund price | 1,287.00p vs 1,287.00p: 0.0002 bp → agreed |
| Secondary vendor reliability | 13/13 agree with the primary source → **RELIABLE** |
| Prices dealt on 30 June | 12.8536 to 12.8725 GBP; the fund price lies inside the range |
| Possible misstatement | EUR −4,297.88 to +655.25, **clearly trivial** |
| Offer consideration (1,310p) | Fund price 1.8% below the offer → corroborated (reasonableness only) |
| **Overall** | **AGREED_SECONDARY_SOURCE.** The exception is **kept open at LOW severity** (was MEDIUM in V1) |

The secondary result is reported separately. It does not count toward headline coverage, and the NAV bridge shows it as
steps 5 to 9 under the baseline independent NAV (`output/nav_evidence_bridge.csv`). The exception closes only when the
exchange's official close has been obtained from a licensed source and filed (section 4).

## 4. Closing the exception: retrieval from a licensed terminal

Retrieve the **unadjusted** close for **30 June 2026** in **GBp**, with volume, and keep the export (screenshot or file with
timestamp and user ID). Expected: about 1,287.00p, volume about 1.07 m.

> Syntax below follows each vendor's standard conventions. Items marked **(confirm on terminal)** depend on how the vendor
> stored the line after the delisting, and should be checked in the help screens before the export is filed.

### Bloomberg Terminal

1. **Load the security by identifier, not by ticker.** Bloomberg may reassign a delisted ticker, and the cancelled line can be
   renamed to a numeric ticker such as `1234567D LN Equity`.
   - Type `GB00BYQ0JC66 <EQUITY> <GO>` (or `/sedol1/BYQ0JC6 <EQUITY>`). If more than one line is offered, choose the
     **London (LN)** line.
   - Fallback: `BEZ LN <EQUITY> <GO>`. Accept it only if `DES` shows ISIN GB00BYQ0JC66 **(confirm on terminal)**.
2. `DES <GO>`: confirm the ISIN, SEDOL BYQ0JC6, exchange London, currency GBp and the status (acquired or delisted, 02-Oct-2026).
3. `HP <GO>`:
   - Range 23/06/2026 to 07/07/2026, period Daily, market **Last Price**, currency left as the native GBp.
   - Read the 30/06/2026 row.
   - Export with `Actions → Export to Excel`.
4. Corporate actions:
   - `CACS <GO>`: no capital change between 30-Jun and 02-Oct-2026.
   - `DVD <GO>`: the 25p Permitted Dividend.
   - `MA <GO>`: the Zurich deal and its timeline.
5. Excel (Bloomberg add-in), unadjusted prices for the one day:

   ```
   =BDH("GB00BYQ0JC66 Equity","PX_LAST,PX_OFFICIAL_CLOSE,PX_OPEN,PX_HIGH,PX_LOW,PX_VOLUME","20260630","20260630",
        "CshAdjNormal=N","CshAdjAbnormal=N","CapChg=N","Days=T")
   =BDP("GB00BYQ0JC66 Equity","CRNCY")         -> expect GBp
   =BDP("GB00BYQ0JC66 Equity","ID_SEDOL1")     -> expect BYQ0JC6
   ```
   - `PX_OFFICIAL_CLOSE` is the exchange's official closing price (LSE closing auction).
   - `PX_LAST` is Bloomberg's last price.
   - Record both. If they differ, the official close is the evidence.
   - If the ISIN alone resolves to a composite line, use `"/isin/GB00BYQ0JC66@LN"` or the numeric LN ticker from step 1
     **(confirm on terminal)**.
6. Python (`blpapi`, `//blp/refdata`, `HistoricalDataRequest`):

   ```python
   req.getElement("securities").appendValue("/isin/GB00BYQ0JC66")          # or the LN ticker from DES
   for f in ("PX_LAST", "PX_OFFICIAL_CLOSE", "PX_VOLUME"):
       req.getElement("fields").appendValue(f)
   req.set("startDate", "20260630"); req.set("endDate", "20260630")
   req.set("periodicitySelection", "DAILY")
   req.set("adjustmentNormal", False); req.set("adjustmentAbnormal", False); req.set("adjustmentSplit", False)
   req.set("nonTradingDayFillOption", "ACTIVE_DAYS_ONLY")   # no carried-forward prices
   ```

### LSEG Workspace (formerly Eikon) / LSEG Data Library

1. **Find the RIC from the ISIN.**
   - Search `GB00BYQ0JC66` (or SEDOL `BYQ0JC6`) and open the London line.
   - While Beazley was listed the RIC was `BEZG.L`. LSEG renames delisted RICs with a caret suffix of month letter and year
     (A = Jan … J = Oct), so expect **`BEZG.L^J26`** **(confirm on terminal)**.
   - Check on the quote page (`DES`) that the ISIN and SEDOL match.
2. Excel (Workspace add-in):

   ```
   =@RDP.Data("BEZG.L^J26","TR.PriceClose(Adjusted=0);TR.PriceCloseDate;TR.Volume;TR.PriceHigh(Adjusted=0);TR.PriceLow(Adjusted=0)",
              "SDate=2026-06-30 EDate=2026-06-30 Frq=D CH=Fd RH=IN")
   ```
   Check the definition of `TR.PriceClose` for LSE equities in the **Data Item Browser (DIB)**. It should be the official
   closing price; record the currency field `TR.PriceCloseCurrency` **(confirm on terminal)**.
3. Python (`lseg-data`):

   ```python
   import lseg.data as ld
   ld.open_session()
   df = ld.get_history(universe=["BEZG.L^J26"],
                       fields=["TR.PriceClose", "TR.PriceCloseDate", "TR.Volume"],
                       start="2026-06-23", end="2026-07-07", interval="daily",
                       parameters={"Adjusted": 0})
   # Historical-pricing fields for the same day: ["OFF_CLOSE", "TRDPRC_1", "ACVOL_UNS"] (confirm in DIB)
   ld.close_session()
   ```
4. **Datastream** (Excel add-in "Time Series Request", or the DSWS API):
   - Series `GB00BYQ0JC66` (Datastream accepts the ISIN).
   - Datatypes **`UP`** (unadjusted price), `P` (adjusted, for comparison) and `VO` (volume).
   - Start and end 30/06/2026, frequency D.
   - Datastream pads non-trading days with the previous value, so check that `VO` > 0 on 30/06/2026 before relying on `UP`.

### Other licensed or contractual sources

- The fund administrator's **pricing source report** for 30-Jun-2026: the vendor, the price, and any price override or
  stale-price exception raised that day.
- The custodian's valuation statement for 30-Jun-2026.
- LSEG / LSE end-of-day data products (official closing prices by SEDOL).

### Filing the evidence

1. Save the export under `data/raw/evidence/terminal/` and record its SHA-256.
2. Add a row to `data/reference/manual_price_evidence.csv`:
   - `evidence_type = EXCHANGE_OFFICIAL_CLOSE`
   - `evidence_date = 2026-06-30`
   - the source, retrieved-by, and timestamp
3. Compare the official close with the fund-implied 12.8700 GBP under the pipeline's tolerance (agree ≤ 10 bp).
4. Record the reviewer sign-off in the exceptions log (`10_Exceptions` in the workpaper). Only then mark the exception closed.

Until that is done, the holding stays `NOT_VERIFIED` at primary-evidence level. The pipeline will not raise coverage to 100%.
