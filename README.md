# tempolocus

tempolocus looks at time-series activity patterns to infer a location.

<img width="1297" height="937" alt="Tempolocus used in AIL Project" src="https://github.com/user-attachments/assets/942d1a3a-768d-491f-aa0a-ab39421a13a0" />


## Using tempolocus 

`tempolocus` accepts two JSON shapes plus timestamp-list imports:

- Weekly hourly buckets: a list of objects containing `day`, `hour`, and `count`.
- Yearly daily buckets: an object containing `year`, `max`, and `nb`, where `nb`
  is a list of `[YYYY-MM-DD, count]` pairs.
- Timestamp lists: either a JSON list of UTC timestamp strings / Unix epoch
  seconds, or a plain text file with one timestamp per line. This is useful for
  PE `TimeDateStamp` / compiled-timestamp values and other event lists that
  should be aggregated into weekly patterns.

Run it from the repository:

```bash
python -m tempolocus samples/weekfull-chan1.json
python -m tempolocus samples/year.json --format text
```

Or install the package locally:

```bash
python -m pip install -e .
tempolocus samples/year-chan1.json --top 10
tempolocus samples/year.json --holiday-profile public-worker --format text
tempolocus samples/year.json --activity-signal peak --format text
tempolocus timestamps.txt --kind timestamps --format text
tempolocus timestamps.txt --start-date 2026-01-01 --end-date 2026-03-31
```

Timestamp strings may use ISO-8601 forms such as `2026-01-05T09:15:00Z`
or `2026-01-05 09:15:00 UTC`; numeric entries are interpreted as Unix epoch
seconds in UTC. The output includes relative heuristic weights and a generic
`analysis.activity_type` classification of `work-time`, `vacation-time`, or
`mixed-time`. Weekly inputs rank timezone offsets, representative IANA zones,
and a `probable_countries` list based on average compatibility across each
country's available reference offsets. Country ranking uses all timezone
candidates independently of `--top`; the five displayed countries may have
reference offsets outside the displayed timezone list. Yearly inputs rank
broad regions by comparing activity on public-holiday calendars.

The legacy field names `probability` and `confidence` are retained for API
compatibility; neither is a statistically calibrated probability of location.
A country match is not independent evidence of geographic origin.

Large timestamp or yearly inputs can be restricted before analysis with the
inclusive `--start-date YYYY-MM-DD` and `--end-date YYYY-MM-DD` options. Either
boundary may be omitted. Date filtering is unavailable for weekly buckets,
because that input shape contains weekdays and hours but no calendar dates.

### Weekly timezone references

The weekly model considers whole-hour offsets and fractional offsets such as
UTC+03:30 for Iran, UTC+05:30 for India and Sri Lanka, and UTC+05:45 for Nepal.
It assumes activity is spread evenly within each UTC hour and allocates counts
to the local hours in proportion to their overlap. Country offsets are
representative modern references. They include selected seasonal offsets,
such as those for Newfoundland and the Chatham Islands. Weekly data cannot
determine whether daylight saving applied. [IANA Time Zone Database](https://www.iana.org/time-zones)

### Weekly behavioural profiles and uncertainty

The default `daytime` profile retains the original work-oriented activity
assumption. `evening` represents a later daily activity pattern; `balanced`
averages the two profiles' scores with equal weight. These illustrative
profiles are not learned or validated against labelled communities. Use
different profiles to assess sensitivity rather than choosing whichever
produces a preferred location.

```bash
tempolocus samples/weekfull-chan1.json --weekly-profile evening
tempolocus samples/weekfull-chan1.json --weekly-profile balanced
```

The quiet-window contrast shrinks timezone scores and confidence towards
zero for weak daily cycles. Tied six-hour quiet windows contribute equally
to the sleep score. A flat daily distribution returns uniform offset weights,
zero confidence, no country suggestions and a null
`analysis.timezone_offset`; the activity classification then uses UTC.
Country weights are normalized average offset compatibility, with no
multi-offset bonus or population prior. This is not a geolocation result,
particularly for aggregated or geographically distributed communities.

Yearly matching uses equal percentile midranks for tied daily counts and
does not arbitrarily choose one tied day as a peak or trough. Flat yearly
activity has zero confidence. Shared holidays, missing observations and
long-term trends still limit the interpretation of holiday matches.

### Supported yearly holiday regions

| Area | Supported regions |
| --- | --- |
| 🌍 Africa | 🇩🇿 Algeria, 🇨🇮 Côte d'Ivoire, 🇪🇬 Egypt, 🇪🇹 Ethiopia, 🇬🇭 Ghana, 🇰🇪 Kenya, 🇲🇦 Morocco, 🇳🇦 Namibia, 🇳🇬 Nigeria, 🇸🇳 Senegal, 🇿🇦 South Africa, 🇹🇳 Tunisia |
| 🌏 Asia-Pacific | 🇦🇺 Australia, 🇨🇳 China, 🇮🇳 India, 🇯🇵 Japan, 🇲🇾 Malaysia, 🇳🇿 New Zealand, 🇰🇵 North Korea, 🇵🇭 Philippines, 🇸🇬 Singapore, 🇰🇷 South Korea, 🇹🇭 Thailand, 🇻🇳 Vietnam |
| 🇪🇺 Europe | 🇦🇹 Austria, 🇧🇪 Belgium, 🇧🇦 Bosnia and Herzegovina, 🇧🇬 Bulgaria, 🇭🇷 Croatia, 🇨🇾 Cyprus, 🇨🇿 Czechia, 🇩🇰 Denmark, 🇪🇪 Estonia, 🇫🇮 Finland, 🇫🇷 France, 🇩🇪 Germany, 🇬🇷 Greece, 🇭🇺 Hungary, 🇮🇸 Iceland, 🇮🇪 Ireland, 🇮🇹 Italy, 🇱🇻 Latvia, 🇱🇹 Lithuania, 🇱🇺 Luxembourg, 🇲🇹 Malta, 🇳🇱 Netherlands, 🇳🇴 Norway, 🇵🇱 Poland, 🇵🇹 Portugal, 🇷🇴 Romania, 🇷🇺 Russia, 🇷🇸 Serbia, 🇸🇰 Slovakia, 🇸🇮 Slovenia, 🇪🇸 Spain, 🇸🇪 Sweden, 🇨🇭 Switzerland, 🇺🇦 Ukraine, 🇬🇧 United Kingdom |
| 🌎 North America & Caribbean | 🇨🇦 Canada, 🇨🇷 Costa Rica, 🇨🇺 Cuba, 🇩🇴 Dominican Republic, 🇬🇹 Guatemala, 🇯🇲 Jamaica, 🇲🇽 Mexico, 🇵🇦 Panama, 🇺🇸 United States |
| 🕌 Middle East | 🇧🇭 Bahrain, 🇮🇷 Iran, 🇮🇱 Israel, 🇯🇴 Jordan, 🇰🇼 Kuwait, 🇱🇧 Lebanon, 🇴🇲 Oman, 🇶🇦 Qatar, 🇸🇦 Saudi Arabia, 🇹🇷 Türkiye, 🇦🇪 United Arab Emirates |
| 🌎 South America | 🇦🇷 Argentina, 🇧🇷 Brazil, 🇨🇱 Chile, 🇨🇴 Colombia, 🇵🇪 Peru, 🇺🇾 Uruguay |

### Additional country references (partial calendars)

The detailed calendars above cover 85 countries. An additional 112 countries
have **fixed-date reference signals**, bringing yearly country coverage to
197: the 193 UN members, the Holy See and Palestine, plus Kosovo (`XK`)
and Taiwan (`TW`). This is a coverage convention, not a statement on sovereignty.

These additional candidates are explicitly labeled `fixed-date references
(partial)` in JSON and text results. They contain selected national and civic
anniversaries only. They omit movable religious holidays, observed-day shifts,
regional holidays and one-off closures, and do not reconstruct historical
holiday laws. A reference date does not imply every worker has the day off.
The same partial references are available in both holiday profiles; the
public-worker profile does not add government closure rules for them.

Afghanistan (`AF`), Albania (`AL`), Andorra (`AD`), Angola (`AO`), Antigua and Barbuda (`AG`), Armenia (`AM`), Azerbaijan (`AZ`), Bahamas (`BS`), Bangladesh (`BD`), Barbados (`BB`), Belarus (`BY`), Belize (`BZ`), Benin (`BJ`), Bhutan (`BT`), Bolivia (`BO`), Botswana (`BW`), Brunei (`BN`), Burkina Faso (`BF`), Burundi (`BI`), Cabo Verde (`CV`), Cambodia (`KH`), Cameroon (`CM`), Central African Republic (`CF`), Chad (`TD`), Comoros (`KM`), Republic of the Congo (`CG`), Democratic Republic of the Congo (`CD`), Djibouti (`DJ`), Dominica (`DM`), Ecuador (`EC`), El Salvador (`SV`), Equatorial Guinea (`GQ`), Eritrea (`ER`), Eswatini (`SZ`), Fiji (`FJ`), Gabon (`GA`), Gambia (`GM`), Georgia (`GE`), Grenada (`GD`), Guinea (`GN`), Guinea-Bissau (`GW`), Guyana (`GY`), Haiti (`HT`), Honduras (`HN`), Indonesia (`ID`), Iraq (`IQ`), Kazakhstan (`KZ`), Kiribati (`KI`), Kosovo (`XK`), Kyrgyzstan (`KG`), Laos (`LA`), Lesotho (`LS`), Liberia (`LR`), Libya (`LY`), Liechtenstein (`LI`), Madagascar (`MG`), Malawi (`MW`), Maldives (`MV`), Mali (`ML`), Marshall Islands (`MH`), Mauritania (`MR`), Mauritius (`MU`), Micronesia (`FM`), Moldova (`MD`), Monaco (`MC`), Mongolia (`MN`), Montenegro (`ME`), Mozambique (`MZ`), Myanmar (`MM`), Nauru (`NR`), Nepal (`NP`), Nicaragua (`NI`), Niger (`NE`), North Macedonia (`MK`), Pakistan (`PK`), Palau (`PW`), Palestine (`PS`), Papua New Guinea (`PG`), Paraguay (`PY`), Rwanda (`RW`), Saint Kitts and Nevis (`KN`), Saint Lucia (`LC`), Saint Vincent and the Grenadines (`VC`), Samoa (`WS`), San Marino (`SM`), Sao Tome and Principe (`ST`), Seychelles (`SC`), Sierra Leone (`SL`), Solomon Islands (`SB`), Somalia (`SO`), South Sudan (`SS`), Sri Lanka (`LK`), Sudan (`SD`), Suriname (`SR`), Syria (`SY`), Taiwan (`TW`), Tajikistan (`TJ`), Tanzania (`TZ`), Timor-Leste (`TL`), Togo (`TG`), Tonga (`TO`), Trinidad and Tobago (`TT`), Turkmenistan (`TM`), Tuvalu (`TV`), Uganda (`UG`), Uzbekistan (`UZ`), Vanuatu (`VU`), Vatican City (`VA`), Venezuela (`VE`), Yemen (`YE`), Zambia (`ZM`), Zimbabwe (`ZW`).

Reference dates are maintained in `tempolocus/country_references.py`;
[national days](https://en.wikipedia.org/wiki/National_day) provide a starting
point for checking national anniversaries. Broader country coverage does not
make these sparse references equivalent to the detailed calendars above.

The expanded calendars include recurring full-day holidays. Turkish lunar
holidays use tabular estimates. Part-day holidays and one-off closures are
outside these references.

- Cyprus uses the Orthodox Easter cycle for Green Monday, Good Friday, Easter
  Monday and Pentecost Monday. [Cyprus holiday calendar](https://www.officeholidays.com/countries/cyprus/2026)
- Jamaica includes Ash Wednesday, National Heroes' Day and applicable
  observed dates for Labour Day and other holidays. [Jamaica holiday calendar](https://www.officeholidays.com/countries/jamaica/2026)
- Malta follows the national and public holidays in Chapter 252, including
  Good Friday. [Malta holiday law](https://legislation.mt/eli/cap/252/eng/pdf)
- Namibia follows the Sunday substitution rule and includes Genocide
  Remembrance Day from 2025. [Namibia Public Holidays Act](https://www.lac.org.na/laws/annoSTAT/Public%20Holidays%20Act%2026%20of%201990.pdf) · [Genocide Remembrance Day](https://www.officeholidays.com/holidays/namibia/namibia-genocide-memorial-day)
- Türkiye includes full days of Ramazan Bayramı and Kurban Bayramı alongside
  civic holidays. [Türkiye holiday law](https://www.lexpera.com.tr/mevzuat/kanunlar/ulusal-bayram-ve-genel-tatiller-hakkinda-kanun-2429)

Yearly analysis treats a lack of activity on holidays as the default signal;
pass `--activity-signal peak` when unusually high activity is the indicator you
want to match instead. Yearly analysis defaults to public holidays and separately
labeled religious observance references;
pass `--holiday-profile public-worker` to add public-sector worker references,
such as state-worker, Golden Week, bridge-day, or administrative closure days,
alongside standard holidays. The public-worker profile includes additional
China and Russia references for government and public-sector closure patterns,
and South American public-servant references with common administrative bridge
or year-end closure days.

The calendars include recent statutory changes such as Ireland's Saint Brigid's
Day, Poland's Christmas Eve holiday, Italy's Saint Francis of Assisi Day from
2026, and Ukraine's revised holiday dates. Published New Zealand Matariki dates
are covered through 2052, while the explicit East Asian lunar reference tables
currently cover Chinese New Year and Chuseok through 2035. Islamic dates are
calendar estimates and can differ by a day from an official local moon-sighting
announcement; regional and one-off government closure announcements should
therefore be treated as reference signals rather than payroll calendars.

The generic activity analysis compares weekly business-hours against
weekend/off-hours activity, or yearly weekday activity against weekend activity.
It is intended as a broad activity-label heuristic rather than a declaration of
why the activity occurred.

### Iranian calendar references

Both yearly holiday profiles include these candidates automatically. They are
holiday reference sets for activity inference, rather than general-purpose
calendar conversion APIs.

| Candidate ID | Reference set |
| --- | --- |
| `IR` | Iran's combined recurring Solar Hijri and Shia public holidays |
| `IR-SOLAR` | Solar Hijri holidays: four Nowruz days, Islamic Republic Day, Sizdah Bedar, Khomeini's death anniversary, 15 Khordad, Revolution Day, Oil Nationalization Day, and leap-year end |
| `IR-SHIA` | Estimated Islamic lunar dates for Tasua, Ashura, Arbaeen, the Prophet and Imams' commemorations, Fatima's martyrdom, Mab'ath, Mahdi's birthday, two Eid al-Fitr days, Eid al-Adha, and Eid al-Ghadir |
| `IR-ZOROASTRIAN-BASTANI` | Seasonal Iranian reference, using the Solar Hijri New Year model |
| `IR-ZOROASTRIAN-FASLI` | Seasonal reference with Nowruz fixed to March 21 |
| `IR-ZOROASTRIAN-QADIMI` | Traditional 365-day calendar, anchored to Nowruz on July 22, 2000 |
| `IR-ZOROASTRIAN-SHAHANSHAHI` | Traditional 365-day calendar, anchored to Nowruz on August 21, 2000 |

The Zoroastrian sets cover Nowruz, Khordad Sal, Tirgan, Mehregan,
Zartosht No-Diso, and the five-day windows of all six Gahambars. These
observances are religious references, not nationwide public holidays. Related
traditions also exist outside Iran, so a match does not uniquely identify Iran.
The labels distinguish the March 21 Fasli convention from the equinox-based
Bastani convention; local practice can vary.

Solar Hijri dates use [Borkowski's Jalali model](https://www.astro.uni.torun.pl/~kb/Papers/EMP/PersianC-EMP.htm),
covering Gregorian New Year starts from 560 through 3798. Dates outside that
model's range are omitted. The Islamic references use a tabular lunar calendar
and explicitly mark every date as estimated; official Iranian moon-sighting
dates can differ. The recurring public-holiday rules follow the
[Iranian holiday calendar](https://en.wikipedia.org/wiki/Public_holidays_in_Iran);
they do not reconstruct past regimes or include one-off closures. Zoroastrian
rules follow the [calendar variants](https://en.wikipedia.org/wiki/Zoroastrian_calendar)
and [festival reference](https://en.wikipedia.org/wiki/Zoroastrian_festivals).

This is a heuristic first pass. Weekly data cannot uniquely identify an IANA
timezone without dates, and yearly data is sensitive to the meaning of the
activity counter.

## Using tempolocus as a Python library

Install `tempolocus` in the Python environment that will import it:

```bash
python -m pip install tempolocus
```

For development against a local checkout, install it in editable mode instead:

```bash
python -m pip install -e .
```

The public package entry points are `detect`, `analyze_activity`, and
`load_json`:

```python
from tempolocus import analyze_activity, detect, load_json

data = load_json("samples/weekfull-chan1.json")
result = detect(data, top=10)

print(result["input_type"])
print(result["results"][0]["label"])
print(result["analysis"]["activity_type"])

activity = analyze_activity(data)
print(activity["activity_type"])
```

### `detect(data, kind="auto", top=5, holiday_profile="standard", activity_signal="lack", start_date=None, end_date=None, weekly_profile="daytime")`

Use `detect` when you want the full inference result. It accepts already-loaded
Python data structures rather than file paths, which makes it suitable for web
services, notebooks, pipelines, and tests. The return value is a dictionary with
metadata, assumptions, signal summaries, and ranked `results`.

Parameters:

- `data`: one of the supported input shapes described below.
- `kind`: `"auto"`, `"weekly"`, `"yearly"`, or `"timestamps"`. Use `"auto"`
  when the input shape is unambiguous; force a kind when your caller already
  knows what it provided.
- `top`: number of ranked timezone or holiday-region candidates to include.
  Must be at least `1`. Country weights are calculated from the full offset
  distribution and up to five countries are returned separately.
- `weekly_profile`: for weekly and timestamp inputs, `"daytime"` (default),
  `"evening"`, or `"balanced"`.
- `holiday_profile`: for yearly inputs, `"standard"` or `"public-worker"`. The
  public-worker profile adds public-sector closure references where available.
- `activity_signal`: for yearly inputs, `"lack"` to match low activity on
  holidays or `"peak"` to match unusually high activity on holidays.
- `start_date` and `end_date`: optional inclusive `YYYY-MM-DD` strings (or
  `datetime.date` values) used to pre-filter timestamp and yearly inputs before
  inference. Weekly buckets cannot be date-filtered because they carry no date.

Weekly hourly bucket example:

```python
from tempolocus import detect

weekly_rows = [
    {"day": day, "hour": hour, "count": 10 if day <= 4 and 9 <= hour <= 17 else 1}
    for day in range(7)
    for hour in range(24)
]

result = detect(weekly_rows, kind="weekly", top=3)
for candidate in result["results"]:
    print(candidate["probability"], candidate["id"], candidate["label"])
```

Timestamp list example:

```python
from tempolocus import detect

timestamps = [
    "2026-01-05T09:15:00Z",
    "2026-01-06 10:30:00 UTC",
    1767605400,  # Unix epoch seconds in UTC
]

result = detect(
    timestamps,
    kind="timestamps",
    start_date="2026-01-01",
    end_date="2026-03-31",
)
print(result["signals"]["timestamps_seen"])
```

Yearly daily bucket example:

```python
from tempolocus import detect

yearly = {
    "year": 2026,
    "max": 42,
    "nb": [
        ["2026-01-01", 0],
        ["2026-01-02", 18],
        ["2026-01-03", 21],
    ],
}

result = detect(
    yearly,
    kind="yearly",
    top=5,
    holiday_profile="public-worker",
    activity_signal="lack",
)
print(result["results"][0]["id"], result["results"][0]["label"])
```

### `analyze_activity(data, kind="auto", start_date=None, end_date=None)`

Use `analyze_activity` when you only need the generic activity classification
without timezone or holiday-region rankings. It returns fields such as
`activity_type`, `score`, and `shares`. Weekly inputs are classified from local
business-hours versus weekend/off-hours activity; yearly inputs compare weekday
and weekend activity. Its optional date boundaries have the same inclusive
semantics as `detect`.

```python
from tempolocus import analyze_activity, load_json

activity = analyze_activity(load_json("samples/year.json"), kind="yearly")
print(activity["activity_type"], activity["score"])
```

### Input shape reference

| Kind | Python shape | Notes |
| --- | --- | --- |
| `weekly` | `list[dict]` with `day`, `hour`, and `count` | `day` is `0` through `6`; `hour` is `0` through `23`; buckets are interpreted as UTC. |
| `yearly` | `dict` with `year`, `max`, and `nb` | `nb` is a list of `[YYYY-MM-DD, count]` pairs. Missing days inside the observed range are filled as zero activity. |
| `timestamps` | `list[str \| int \| float]` | Strings are parsed as UTC timestamps; numbers are Unix epoch seconds in UTC. |

Invalid inputs raise `tempolocus.core.DetectionError`, a subclass of
`ValueError`. Catch it around user-supplied data if you need to return a custom
error response:

```python
from tempolocus import detect
from tempolocus.core import DetectionError

try:
    result = detect(user_supplied_data)
except DetectionError as error:
    result = {"error": str(error)}
```

## Example (illustrative output; scores vary by version) 

~~~
$ python -m tempolocus samples/weekfull-chan1.json --format text -n 10 --holiday-profile public-worker
input_type: weekly_timeseries
confidence: 0.116
activity_type: mixed-time (0.018)
assumptions:
  - Hourly buckets are interpreted as UTC; timezone candidates are offsets that make the activity look locally human.
  - For fractional offsets, activity is distributed proportionally across the overlapping local hour buckets.
  - Weekly data cannot distinguish all IANA zones sharing the same offset, and daylight saving time is not inferable without dates.
probable_countries:
  0.182  Russia (UTC+02:00, UTC+03:00, UTC+04:00, UTC+05:00, UTC+06:00)
  0.032  France (UTC+03:00, UTC+04:00)
  0.027  Egypt (UTC+02:00, UTC+03:00)
  0.027  Israel (UTC+02:00, UTC+03:00)
  0.027  Lebanon (UTC+02:00, UTC+03:00)
results:
  0.114  timezone: UTC+04:30 Afghanistan
          utc_quiet_window=19:00-01:00; local_quiet_window=23:30-05:30; quiet_activity_ratio=0.366; local_quiet_center=2.0
  0.111  timezone: UTC+05 Pakistan / Central Asia
          utc_quiet_window=19:00-01:00; local_quiet_window=00:00-06:00; quiet_activity_ratio=0.366; local_quiet_center=2.5
  0.104  timezone: UTC+04 Gulf / Caucasus
          utc_quiet_window=19:00-01:00; local_quiet_window=23:00-05:00; quiet_activity_ratio=0.366; local_quiet_center=1.5
  0.097  timezone: UTC+05:30 India / Sri Lanka
          utc_quiet_window=19:00-01:00; local_quiet_window=00:30-06:30; quiet_activity_ratio=0.366; local_quiet_center=3.0
  0.088  timezone: UTC+03:30 Iran
          utc_quiet_window=19:00-01:00; local_quiet_window=22:30-04:30; quiet_activity_ratio=0.366; local_quiet_center=1.0
  0.087  timezone: UTC+05:45 Nepal
          utc_quiet_window=19:00-01:00; local_quiet_window=00:45-06:45; quiet_activity_ratio=0.366; local_quiet_center=3.25
  0.076  timezone: UTC+06 Bangladesh / Bhutan
          utc_quiet_window=19:00-01:00; local_quiet_window=01:00-07:00; quiet_activity_ratio=0.366; local_quiet_center=3.5
  0.069  timezone: UTC+03 East Africa / Arabia / Moscow
          utc_quiet_window=19:00-01:00; local_quiet_window=22:00-04:00; quiet_activity_ratio=0.366; local_quiet_center=0.5
  0.054  timezone: UTC+06:30 Myanmar
          utc_quiet_window=19:00-01:00; local_quiet_window=01:30-07:30; quiet_activity_ratio=0.366; local_quiet_center=4.0
  0.038  timezone: UTC+02 Eastern Europe / southern Africa
          utc_quiet_window=19:00-01:00; local_quiet_window=21:00-03:00; quiet_activity_ratio=0.366; local_quiet_center=23.5
~~~

## License

This project is licensed under the GNU Affero General Public License v3.0 or
later. See [LICENSE](LICENSE) for details.

