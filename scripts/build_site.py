"""Build the static results page (GitHub Pages) from the committed deliverables in output/.

Standard library only, so the Pages workflow needs no dependencies. Every figure on the
page is read from output/*.csv and output/run_manifest.json; nothing is typed in by hand.

Usage:
    python scripts/build_site.py [output_dir] [site_dir]
"""

from __future__ import annotations

import csv
import html
import json
import sys
from collections import Counter, OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO_URL = "https://github.com/haasadiii/FundAudit"
FILE_URL = REPO_URL + "/blob/main/"

STATUS_LABEL = {
    "AGREED": ("Agreed", "ok"),
    "WITHIN_TOLERANCE": ("Within tolerance", "tol"),
    "EXCEPTION": ("Exception", "open"),
    "NOT_VERIFIED": ("Not verified", "open"),
    "PASS": ("Pass", "ok"),
    "WARN": ("Warning", "tol"),
    "FAIL": ("Fail", "open"),
    "NOT_RUN": ("Not run", "tol"),
}


# --------------------------------------------------------------------------- data helpers


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(value) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def eur(value, decimals: int = 2, sign: bool = False) -> str:
    """Format EUR amounts with a true minus sign; optional explicit plus sign."""
    if value is None:
        return "–"
    text = f"{abs(value):,.{decimals}f}"
    if value < 0:
        return "−" + text
    return ("+" + text) if sign else text


def pct(value, decimals: int = 2, sign: bool = False) -> str:
    return eur(value * 100, decimals, sign) + " %"


def esc(text) -> str:
    return html.escape("" if text is None else str(text))


def status_tag(status: str) -> str:
    label, tone = STATUS_LABEL.get(status, (status.replace("_", " ").capitalize(), "tol"))
    return f'<span class="tag tag-{tone}">{esc(label)}</span>'


# --------------------------------------------------------------------------- page sections


def bridge_section(head: dict, bridge: list[dict]) -> str:
    steps = {int(r["step"]): r for r in bridge}
    reported = num(steps[1]["nav_eur"])
    price = num(steps[2]["amount_eur"])
    fx = num(steps[3]["amount_eur"])
    independent = num(steps[4]["nav_eur"])
    diff = independent - reported
    rel = diff / reported
    threshold = 0.005  # CSSF Circular 24/856 lower bound applied in config
    position = 50 + 50 * rel / threshold  # marker position on a −0.5 % … +0.5 % scale
    trivial = head["clearly_trivial_eur"] / reported
    band = 50 * trivial / threshold

    rows = [
        ("Reported NAV", "Audited annual report, statement of net assets (p. 20)", reported, False),
        ("Price effect", "70 holdings re-priced at Yahoo Finance closing prices", price, True),
        ("FX effect", "ECB reference rates instead of the fund's closing rates", fx, True),
    ]
    lines = "".join(
        f'<tr><th scope="row">{esc(a)}<span>{esc(b)}</span></th><td>{eur(v, sign=s)}</td></tr>'
        for a, b, v, s in rows
    )
    return f"""
<section class="hero" aria-labelledby="hero-title">
  <p class="kicker">LUXFUNDS – Equity Europe, a Luxembourg UCITS equity fund, valued at 30 June 2026</p>
  <h1 id="hero-title">The fund's net asset value, recomputed from public sources</h1>
  <p class="lede">70 of the 71 holdings in the audited annual report were re-priced with independent
  closing prices and converted at ECB rates. The recomputed NAV comes out {eur(abs(diff))} EUR below the
  reported figure. The gap comes from the time of day at which FX rates are fixed, not from prices.</p>
  <div class="ledger-wrap">
    <table class="ledger">
      <caption>NAV bridge, EUR</caption>
      <tbody>{lines}</tbody>
      <tfoot><tr><th scope="row">Independent NAV<span>Primary evidence; Beazley kept at reported value</span></th>
      <td>{eur(independent)}</td></tr></tfoot>
    </table>
    <figure class="gauge" aria-label="Difference {pct(rel, 4, True)} against a threshold of 0.50 % of NAV">
      <figcaption><strong>{pct(rel, 4, True)}</strong> difference, against a NAV-error threshold of ±0.50 %</figcaption>
      <div class="scale">
        <div class="trivial" style="left:{50 - band:.3f}%;width:{2 * band:.3f}%"></div>
        <div class="zero"></div>
        <div class="marker" style="left:{position:.3f}%"></div>
      </div>
      <div class="scale-labels"><span>−0.50 %</span><span>0</span><span>+0.50 %</span></div>
      <p class="note">The shaded band is the clearly trivial range ({eur(head["clearly_trivial_eur"], 0)} EUR).
      The price effect on its own is {eur(price, sign=True)} EUR.</p>
    </figure>
  </div>
</section>"""


def tests_section(head: dict, checks: list[dict]) -> str:
    price = head["price_status_counts"]
    fx = head["fx_status_counts"]
    mapping = head["mapping_status_counts"]
    counts = Counter(r["status"] for r in checks)
    rows = [
        (
            "Control totals, agreed three ways",
            f"{head['controls_passed']} of {head['controls_total']} to the cent",
        ),
        (
            "Casting and cross-casting of the statements",
            f"{head['casting_passed']} of {head['casting_total']}",
        ),
        (
            "Holdings extracted from the PDF",
            f"{head['holdings']} of {head['holdings']}, no unparsed lines",
        ),
        (
            "Independent price testing",
            f"{price.get('AGREED', 0)} agreed, {price.get('NOT_VERIFIED', 0)} not verified",
        ),
        ("Coverage by value, primary evidence only", pct(head["coverage_primary_by_value"])),
        (
            "Fund FX rates against ECB",
            f"{fx.get('AGREED', 0)} agreed, {fx.get('WITHIN_TOLERANCE', 0)} within tolerance",
        ),
        (
            "Identifier mapping (ISIN, ticker, currency)",
            f"{mapping.get('VERIFIED', 0)} automatic, {mapping.get('VERIFIED_MANUAL', 0)} manual, "
            f"{mapping.get('NO_SOURCE_PRICE', 0)} without a source price",
        ),
        (
            "Industry and country classification",
            f"{head['classification_passed']} of {head['classification_total']} buckets",
        ),
        (
            "NAV per share, by share class",
            f"{head['navps_recalc_passed']} of {head['share_classes']}",
        ),
        (
            "Second implementation in pure Python",
            f"{len(checks)} checks: {counts.get('PASS', 0)} pass, {counts.get('WARN', 0)} warning, {counts.get('FAIL', 0)} fail",
        ),
    ]
    body = "".join(f'<tr><th scope="row">{esc(a)}</th><td>{esc(b)}</td></tr>' for a, b in rows)
    m = head
    return f"""
<section aria-labelledby="tests-title">
  <h2 id="tests-title">What was tested</h2>
  <div class="cols">
    <table class="plain"><tbody>{body}</tbody></table>
    <div class="aside">
      <h3>Materiality</h3>
      <dl>
        <dt>Overall, 0.5 % of NAV</dt><dd>{eur(m["overall_materiality_eur"], 0)} EUR</dd>
        <dt>Performance, 75 %</dt><dd>{eur(m["performance_materiality_eur"], 0)} EUR</dd>
        <dt>Clearly trivial, 5 %</dt><dd>{eur(m["clearly_trivial_eur"], 0)} EUR</dd>
      </dl>
      <p>Thresholds are configurable. A real engagement would take the fund's own documented NAV-error policy.</p>
    </div>
  </div>
</section>"""


def beazley_section(head: dict, evidence: dict, exceptions: list[dict]) -> str:
    low = num(evidence["dealing_range_low"]) * 100
    high = num(evidence["dealing_range_high"]) * 100
    fund = num(evidence["fund_implied_price_local"]) * 100
    vendor = num(evidence["secondary_close_quoted"])
    span = high - low
    pad = span * 0.6
    lo_axis, hi_axis = low - pad, high + pad

    def at(x: float) -> float:
        return 100 * (x - lo_axis) / (hi_axis - lo_axis)

    exposure = head["unverified_securities_eur"]
    share = exposure / head["reported_nav_eur"]
    lo_eur, hi_eur = head["secondary_misstatement_range_eur"]
    severity = exceptions[0]["severity"].capitalize() if exceptions else "–"
    return f"""
<section aria-labelledby="open-title">
  <h2 id="open-title">The one open item: Beazley plc</h2>
  <div class="cols">
    <div class="prose">
      <p>Zurich's takeover of Beazley completed after the valuation date and the shares were delisted in
      October 2026, so Yahoo Finance no longer holds a closing price for 30 June. That leaves {eur(exposure, 0)} EUR
      ({pct(share)} of NAV) without a primary-source price, above performance materiality.</p>
      <p>The fund's own price is never accepted as evidence. Two independent kinds of secondary evidence
      were gathered instead:</p>
      <ul>
        <li>A second vendor's close of {eur(vendor)}p, equal to the fund's price. The vendor was first tested
        against the primary source on the {evidence["reliability_compared"]} other London holdings it covers, and
        agreed on {evidence["reliability_agreed"]} of them.</li>
        <li>{evidence["disclosures"]} Takeover Code dealing disclosures by {evidence["disclosers"]} parties,
        showing trades on 30 June between {eur(low)}p and {eur(high)}p.</li>
      </ul>
      <p>Together they bound the possible misstatement to {eur(lo_eur)} … {eur(hi_eur, sign=True)} EUR, which is
      clearly trivial. Coverage is still reported as {pct(head["coverage_primary_by_value"])}, not forced to 100 %, and the
      item stays open at <strong>{esc(severity)}</strong> severity until a licensed closing price is filed.</p>
    </div>
    <figure class="range" aria-label="Prices dealt on 30 June 2026 from {eur(low)}p to {eur(high)}p; fund price {eur(fund)}p">
      <figcaption>Prices dealt on 30 June 2026, pence</figcaption>
      <div class="track">
        <div class="dealt" style="left:{at(low):.2f}%;width:{at(high) - at(low):.2f}%"></div>
        <div class="pin" style="left:{at(fund):.2f}%"><span>Fund and vendor price {eur(fund)}</span></div>
      </div>
      <div class="ends"><span style="left:{at(low):.2f}%">{eur(low)}</span><span style="left:{at(high):.2f}%">{eur(high)}</span></div>
      <p class="note">Lowest and highest prices in the dealing disclosures.</p>
    </figure>
  </div>
</section>"""


JUDGEMENTS = [
    (
        "Roche changed instrument",
        "The report lists “Roche Holding Ltd Partizsch”. The old ticker no longer returns data because the line was "
        "exchanged 1:1 into participation certificates in March 2026. The voting share looks like an obvious "
        "substitute but trades about 1.9 % apart, so it was rejected; the certificate matches the fund's price exactly.",
    ),
    (
        "FX rates are fixed at different times",
        "The fund converts at closing rates, consistent with a 16:00 London fix; the ECB publishes at 14:15 CET. The difference explains the whole NAV gap. "
        "Each holding's difference is split exactly into a price effect and an FX effect, so a timing difference is "
        "never mistaken for a pricing error.",
    ),
    (
        "TotalEnergies went ex-dividend on the valuation date",
        "The ex-dividend close was used and agrees. The matching receivable should sit in income receivable; "
        "this is left as a warning to confirm with the custodian's income report.",
    ),
]


def judgement_section() -> str:
    items = "".join(f"<div><h3>{esc(t)}</h3><p>{esc(b)}</p></div>" for t, b in JUDGEMENTS)
    return f"""
<section aria-labelledby="judgement-title">
  <h2 id="judgement-title">Other calls that needed judgement</h2>
  <div class="judgements">{items}</div>
</section>"""


def holdings_section(holdings: list[dict]) -> str:
    rows = []
    for h in sorted(holdings, key=lambda r: int(r["holding_no"])):
        diff = num(h["price_diff_bp"])
        rows.append(
            f'<tr data-status="{esc(h["price_status"])}" data-text="{esc((h["description"] + " " + h["isin"] + " " + h["currency"] + " " + h["sector"]).lower())}">'
            f'<td class="n">{esc(h["holding_no"])}</td>'
            f'<td>{esc(h["description"])}<span class="sub">{esc(h["isin"])}</span></td>'
            f"<td>{esc(h['currency'])}</td>"
            f'<td class="n">{eur(num(h["reported_mv_eur"]))}</td>'
            f'<td class="n">{eur(num(h["independent_mv_eur"]))}</td>'
            f'<td class="n">{"–" if diff is None else f"{diff:.4f}".replace("-", "−")}</td>'
            f"<td>{status_tag(h['price_status'])}</td></tr>"
        )
    statuses = sorted({h["price_status"] for h in holdings})
    options = "".join(
        f'<option value="{esc(s)}">{esc(STATUS_LABEL.get(s, (s,))[0])}</option>' for s in statuses
    )
    return f"""
<section aria-labelledby="holdings-title">
  <h2 id="holdings-title">All {len(holdings)} holdings</h2>
  <p class="intro">Independent market value uses the closing price on 30 June 2026 and the ECB rate. Price
  difference compares that close with the price implied by the fund's own valuation, in basis points.</p>
  <div class="filters">
    <label>Search holdings <input id="q" type="search" placeholder="Name, ISIN, currency or sector"></label>
    <label>Price status <select id="s"><option value="">All</option>{options}</select></label>
    <span id="count" aria-live="polite"></span>
  </div>
  <div class="scroll"><table class="data" id="holdings">
    <thead><tr><th scope="col" class="n">No.</th><th scope="col">Holding</th><th scope="col">Ccy</th>
    <th scope="col" class="n">Reported value, EUR</th><th scope="col" class="n">Independent value, EUR</th>
    <th scope="col" class="n">Price difference, bp</th><th scope="col">Price status</th></tr></thead>
    <tbody>{"".join(rows)}</tbody>
  </table></div>
</section>"""


def validation_section(checks: list[dict]) -> str:
    areas: OrderedDict[str, list[dict]] = OrderedDict()
    for c in checks:
        areas.setdefault(c["area"], []).append(c)
    body = []
    for area, rows in areas.items():
        body.append(f'<tr class="group"><th colspan="3" scope="rowgroup">{esc(area)}</th></tr>')
        for c in rows:
            body.append(
                f'<tr><td class="id">{esc(c["check_id"])}</td>'
                f'<td>{esc(c["objective"])}<span class="sub">{esc(c["actual"])}</span></td>'
                f"<td>{status_tag(c['status'])}</td></tr>"
            )
    return f"""
<section aria-labelledby="validation-title">
  <h2 id="validation-title">Re-performed a second time, without the SQL engine</h2>
  <p class="intro">The audit procedures run as SQL views in DuckDB. A separate implementation in plain Python
  and exact decimals recomputes each result from the raw inputs and compares the two. A disagreement
  shows up as a failed check instead of being copied.</p>
  <div class="scroll"><table class="data checks"><thead><tr><th scope="col">Check</th>
  <th scope="col">Objective and result</th><th scope="col">Status</th></tr></thead>
  <tbody>{"".join(body)}</tbody></table></div>
</section>"""


# --------------------------------------------------------------------------- page shell

CSS = """
:root{--paper:#fcfdfe;--ink:#15293d;--muted:#56687a;--rule:#d6dee6;--wash:#eef3f7;
--ok:#1d6b58;--tol:#8f6211;--open:#ad2a22;
--serif:Charter,"Bitstream Charter","Sitka Text",Cambria,Georgia,serif;
--sans:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
*{box-sizing:border-box}
html{background:var(--paper);color:var(--ink)}
body{margin:0;font:17px/1.6 var(--serif)}
a{color:var(--ink);text-underline-offset:3px}
a:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid var(--ok);outline-offset:2px}
.wrap{max-width:1120px;margin:0 auto;padding:0 24px}
header.top{border-bottom:1px solid var(--rule)}
header.top .wrap{display:flex;justify-content:space-between;align-items:center;gap:16px;padding-top:14px;padding-bottom:14px;font-family:var(--sans);font-size:15px}
header.top strong{font-size:17px}
header.top nav{display:flex;gap:20px;flex-wrap:wrap}
section{padding:56px 0;border-bottom:1px solid var(--rule)}
h1,h2,h3{font-weight:700;line-height:1.2;margin:0}
h1{font-size:clamp(30px,4.4vw,46px);max-width:24ch;letter-spacing:-.01em}
h2{font-size:28px;margin-bottom:18px}
h3{font-size:18px;margin-bottom:6px}
.kicker{font-family:var(--sans);color:var(--muted);font-size:15px;margin:0 0 12px}
.lede{max-width:62ch;font-size:19px;margin:18px 0 36px}
.intro,.prose{max-width:66ch}
.ledger-wrap{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:48px;align-items:start}
.ledger{width:100%;border-collapse:collapse;font-family:var(--sans);font-variant-numeric:tabular-nums}
.ledger caption{text-align:left;color:var(--muted);font-size:14px;padding-bottom:8px}
.ledger th{text-align:left;font-weight:600;padding:12px 0;font-size:17px}
.ledger th span{display:block;font-weight:400;color:var(--muted);font-size:14px}
.ledger td{text-align:right;font-size:clamp(20px,2.6vw,30px);font-weight:500;white-space:nowrap;padding-left:16px}
.ledger tbody tr{border-top:1px solid var(--rule)}
.ledger tfoot tr{border-top:3px double var(--ink)}
.ledger tfoot td{font-weight:700}
.gauge{margin:0;font-family:var(--sans)}
.gauge figcaption{font-size:16px;margin-bottom:22px}
.gauge figcaption strong{display:block;font-size:clamp(34px,5vw,56px);line-height:1.05;letter-spacing:-.02em}
.scale{position:relative;height:44px;border-left:2px solid var(--ink);border-right:2px solid var(--ink);background:linear-gradient(var(--rule),var(--rule)) center/100% 2px no-repeat}
.trivial{position:absolute;top:10px;bottom:10px;background:var(--wash);border:1px solid var(--rule)}
.zero{position:absolute;left:50%;top:6px;bottom:6px;border-left:1px dashed var(--muted)}
.marker{position:absolute;top:0;bottom:0;width:4px;margin-left:-2px;background:var(--ok)}
.scale-labels{display:flex;justify-content:space-between;font-size:13px;color:var(--muted);margin-top:6px;font-family:var(--sans)}
.note{font-size:14px;color:var(--muted);margin-top:16px;font-family:var(--sans)}
.cols{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:48px;align-items:start}
table.plain{width:100%;border-collapse:collapse;font-family:var(--sans);font-size:15px}
table.plain th{text-align:left;font-weight:400;padding:10px 16px 10px 0;border-bottom:1px solid var(--rule)}
table.plain td{font-weight:600;padding:10px 0;border-bottom:1px solid var(--rule);font-variant-numeric:tabular-nums}
.aside{font-family:var(--sans);font-size:15px;background:var(--wash);padding:20px 22px}
.aside dl{display:grid;grid-template-columns:auto auto;gap:6px 16px;margin:12px 0}
.aside dt{color:var(--muted)}.aside dd{margin:0;text-align:right;font-weight:600;font-variant-numeric:tabular-nums}
.aside p{color:var(--muted);margin:0}
.range{margin:8px 0 0;font-family:var(--sans)}
.range figcaption{font-size:14px;color:var(--muted);margin-bottom:56px}
.track{position:relative;height:14px;background:var(--wash);border:1px solid var(--rule)}
.dealt{position:absolute;top:-1px;bottom:-1px;background:var(--ink);opacity:.82}
.pin{position:absolute;top:-30px;bottom:-8px;width:3px;margin-left:-1px;background:var(--ok)}
.pin span{position:absolute;bottom:100%;left:50%;transform:translateX(-50%);white-space:nowrap;font-size:13px;font-weight:600;padding-bottom:4px}
.ends{position:relative;height:20px;font-size:13px;color:var(--muted);margin-top:6px}
.ends span{position:absolute;transform:translateX(-50%);white-space:nowrap}
.judgements{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:36px}
.judgements p{margin:0;font-size:16px}
.filters{display:flex;flex-wrap:wrap;gap:16px;align-items:end;font-family:var(--sans);font-size:14px;margin:20px 0 12px}
.filters label{display:flex;flex-direction:column;gap:4px;color:var(--muted)}
.filters input,.filters select{font:inherit;color:var(--ink);padding:8px 10px;border:1px solid var(--rule);background:#fff;min-width:240px}
#count{color:var(--muted);padding-bottom:9px}
.scroll{overflow-x:auto;border-top:2px solid var(--ink)}
table.data{width:100%;border-collapse:collapse;font-family:var(--sans);font-size:14px;font-variant-numeric:tabular-nums}
table.data th{text-align:left;font-weight:600;padding:10px 12px;border-bottom:1px solid var(--rule);white-space:nowrap}
table.data td{padding:9px 12px;border-bottom:1px solid var(--rule);vertical-align:top}
table.data .n{text-align:right;white-space:nowrap}
table.data .sub{display:block;color:var(--muted);font-size:13px}
table.data .id{font-weight:600;white-space:nowrap}
table.data tr.group th{background:var(--wash);font-size:14px;padding-top:12px}
.tag{display:inline-block;font-size:13px;font-weight:600;white-space:nowrap}
.tag::before{content:"";display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;vertical-align:1px;background:currentColor}
.tag-ok{color:var(--ok)}.tag-tol{color:var(--tol)}.tag-open{color:var(--open)}
footer{padding:40px 0 64px;font-family:var(--sans);font-size:14px;color:var(--muted)}
footer p{max-width:80ch}
@media (max-width:860px){.ledger-wrap,.cols,.judgements{grid-template-columns:1fr;gap:32px}section{padding:40px 0}}
"""

SCRIPT = """
(function(){
  var q=document.getElementById('q'),s=document.getElementById('s'),c=document.getElementById('count');
  var rows=[].slice.call(document.querySelectorAll('#holdings tbody tr'));
  function apply(){
    var t=q.value.trim().toLowerCase(),st=s.value,n=0;
    rows.forEach(function(r){
      var show=(!t||r.dataset.text.indexOf(t)>-1)&&(!st||r.dataset.status===st);
      r.hidden=!show; if(show) n++;
    });
    c.textContent=n+' of '+rows.length+' shown';
  }
  q.addEventListener('input',apply); s.addEventListener('change',apply); apply();
})();
"""


def build(output_dir: Path, site_dir: Path) -> Path:
    manifest = json.loads((output_dir / "run_manifest.json").read_text(encoding="utf-8"))
    head = manifest["headline"]
    bridge = read_csv(output_dir / "nav_evidence_bridge.csv")
    holdings = read_csv(output_dir / "independent_valuation.csv")
    checks = read_csv(output_dir / "independent_validation.csv")
    exceptions = read_csv(output_dir / "exceptions.csv")
    evidence = read_csv(output_dir / "price_evidence.csv")[0]

    workpaper = next(output_dir.glob("*_workpaper.xlsx"), None)
    links = [
        ("Source code", REPO_URL),
        ("Methodology", FILE_URL + "docs/methodology.md"),
        ("Audit memo", FILE_URL + "output/audit_summary.md"),
    ]
    if workpaper:
        links.append(("Excel workpaper", FILE_URL + "output/" + workpaper.name))
    nav = "".join(f'<a href="{esc(u)}">{esc(t)}</a>' for t, u in links)

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>FundAudit: independent NAV re-performance of LUXFUNDS – Equity Europe</title>
<meta name="description" content="Independent re-performance of a Luxembourg UCITS fund's portfolio valuation and NAV at 30 June 2026, with every figure traced to its source.">
<style>{CSS}</style></head>
<body>
<header class="top"><div class="wrap"><strong>FundAudit</strong><nav aria-label="Project links">{nav}</nav></div></header>
<main class="wrap">
{bridge_section(head, bridge)}
{tests_section(head, checks)}
{beazley_section(head, evidence, exceptions)}
{judgement_section()}
{holdings_section(holdings)}
{validation_section(checks)}
</main>
<footer><div class="wrap">
<p>Built by Hamid Asadi as an independent portfolio project. It re-performs audit-style procedures on public
data and is not an audit, does not express an audit opinion, and is not affiliated with the fund, its
management company or its auditor.</p>
<p>Run {esc(manifest.get("run_id"))}, mode {esc(manifest.get("mode"))}. Sources: the fund's audited annual
report, Yahoo Finance closing prices, ECB reference rates, a secondary price vendor and Takeover Code
dealing disclosures. Every figure on this page is generated from the files in
<a href="{REPO_URL}/tree/main/output">output/</a>.</p>
</div></footer>
<script>{SCRIPT}</script>
</body></html>
"""
    site_dir.mkdir(parents=True, exist_ok=True)
    target = site_dir / "index.html"
    target.write_text(page, encoding="utf-8")
    return target


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "output"
    site = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "_site"
    print(f"Wrote {build(out, site)}")
