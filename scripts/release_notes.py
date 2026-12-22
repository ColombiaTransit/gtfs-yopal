"""Check the built feed and print the release notes in Markdown."""
import csv
import io
import json
import sys
import zipfile
from collections import defaultdict
from pathlib import Path


def main(directory):
    notices = json.loads((directory / "validation/report.json").read_text())["notices"]
    count = lambda level: sum(n.get("totalNotices", 0) for n in notices if n.get("severity") == level)
    if count("ERROR"):
        raise SystemExit("Validator errors; refusing release")
    with zipfile.ZipFile(directory / "gtfs-yopal.zip") as z:
        rows = lambda name: list(csv.DictReader(io.StringIO(z.read(name + ".txt").decode())))
        routes, stops, info, trips, bands = rows("routes"), rows("stops"), rows("feed_info")[0], rows("trips"), rows("frequencies")
        agency = {a["agency_id"]: a["agency_name"] for a in rows("agency")}
    day = lambda d: f"{d[:4]}-{d[4:6]}-{d[6:]}"
    route = {t["trip_id"]: (t["route_id"], t["service_id"]) for t in trips}
    hours = defaultdict(str)
    for f in bands:
        hours[route[f["trip_id"]]] = f"{f['start_time'][:5]}-{f['end_time'][:5]}, every {int(f['headway_secs']) // 60} min"
    print("""GTFS feed for the city buses of Yopal, in Casanare. Unofficial: made by ColombiaTransit, not by the city or the bus companies.

**Only 7 of the 14 authorised routes are included.** The other seven (1, 4, 5, 7, 11, 12 and 14) do not run according to [InfoBusetas](https://infobusetas.click/yopal), a citizen website that was updated on 7 December 2026. A [news report of 18 December](https://prensalibrecasanare.com/yopal/58612-dejaron-a-las-amyricas-casi-sin-transporte-les-quitaron-dos-de-las-tres-rutas-urbanas-denuncia-edil-de-yopal.html) confirms this for 7 and 11.

**All stops and passing times are estimates.** Hours and headways also come from InfoBusetas. The companies and the city publish no current timetable.

**Download:** https://github.com/ColombiaTransit/gtfs-yopal/releases/latest/download/gtfs-yopal.zip

| Company | Route | Weekdays | Saturday | Sunday and public holidays |
|---|---|---|---|---|""")
    for r in routes:
        cells = " | ".join(hours[r["route_id"], s] or "no service" for s in ("weekday", "saturday", "sunday"))
        print(f"| {agency[r['agency_id']]} | {r['route_short_name']} {r['route_long_name']} | {cells} |")
    print(f"""
The hours are the first and last departure from the start of the route. Each route is one loop.

Valid from {day(info['feed_start_date'])} to {day(info['feed_end_date'])}. {len(stops)} stops. MobilityData validator: errors 0, warnings {count('WARNING')}.

## From published sources

- **Companies and streets:** [Decreto 090 of 2019](https://yopalcasanare.micolombiadigital.gov.co/sites/yopalcasanare/content/files/000656/32793_decreto-090-por-el-cual-se-adopta-mediante-los-instrumentos.pdf) of the municipality. It lists the streets of every route.
- **Hours and headways:** InfoBusetas. They are more limited than the decree allows. In the decree most routes run until 19:00 every day.

## Assumptions

- **Lines:** traced along the streets in the decree, with respect for one-way streets. The feed follows the current map of InfoBusetas where it differs from the decree:
  - 3 starts further south in Llano Lindo. In 2024 the city had [not approved](https://prensalibrecasanare.com/yopal/52190-cambio-no-autorizado-de-ruta-de-transporte-pblico-en-yopal-generu-controversia.html) a move of this terminus.
  - 6 starts in Sueño Real.
  - 10 goes through Carrera 40 and Calle 52 to Villa David.
  - 13 continues to the new hospital.
- **Bus stops:** placed near street crossings, about every 300 metres. No official list of stops was found.
- **Travel times:** route 8 takes 68 minutes, the median of 90 trips in the municipal tariff study of 2024. The other routes use 15 km/h, close to the speed of route 8.
- **Public holidays:** run as Sundays, as on InfoBusetas. Routes 6 and 10 have no service then.
- **Route 13:** all four companies run it together, so it is listed under their joint name TUYO.

**Not included:** rural buses and fares.

Corrections are welcome as an [issue](https://github.com/ColombiaTransit/gtfs-yopal/issues), in Spanish or English. [PROVENANCE.md](https://github.com/ColombiaTransit/gtfs-yopal/blob/main/data/PROVENANCE.md) describes how the data was made.

Lines, stops and stop names contain data © OpenStreetMap contributors, available under the [ODbL](https://www.openstreetmap.org/copyright).

> **En español:** feed no oficial. Incluye las 7 rutas que prestan servicio en diciembre de 2026: 2, 3, 6, 8, 9, 10 y 13. Los recorridos vienen del Decreto 090 de 2019 y los horarios y frecuencias de InfoBusetas. Todos los paraderos y las horas de paso son aproximados.""")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
