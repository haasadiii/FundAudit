from datetime import date

import pytest

from fundaudit.market.ecb import build_url, parse_ecb_csv

SAMPLE = """KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE,OBS_STATUS,TITLE
EXR.D.GBP.EUR.SP00.A,D,GBP,EUR,SP00,A,2026-06-29,0.86215,A,UK pound sterling/Euro
EXR.D.GBP.EUR.SP00.A,D,GBP,EUR,SP00,A,2026-06-30,0.86178,A,UK pound sterling/Euro
EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-06-30,1.1394,A,US dollar/Euro
EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-07-01,,A,US dollar/Euro
"""


def test_parse_ecb_csv():
    df = parse_ecb_csv(SAMPLE)
    assert len(df) == 3  # empty observation dropped
    row = df[(df.currency == "GBP") & (df.rate_date == date(2026, 6, 30))].iloc[0]
    assert row["rate"] == pytest.approx(0.86178)


def test_parse_ecb_csv_rejects_non_eur_denominator():
    with pytest.raises(ValueError):
        parse_ecb_csv(SAMPLE.replace(",GBP,EUR,", ",GBP,USD,"))


def test_build_url_sorted_and_deduplicated():
    url, params = build_url(
        "https://data-api.ecb.europa.eu/service/data/EXR/",
        ["USD", "GBP", "USD"],
        date(2026, 6, 20),
        date(2026, 7, 3),
    )
    assert url.endswith("/EXR/D.GBP+USD.EUR.SP00.A")
    assert params == {"startPeriod": "2026-06-20", "endPeriod": "2026-07-03", "format": "csvdata"}
