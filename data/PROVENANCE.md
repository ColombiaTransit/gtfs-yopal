# Where the data comes from

Made on 22 December 2026 from:

- **Decreto 090 of 2019** of Yopal: companies and [streets per route](../research/decreto_090_2019_itineraries.csv).
- **InfoBusetas**, a citizen website of Colmind Studio, updated on 7 December 2026: which routes run, and their [hours and headways](../research/service-2026-12.csv). https://infobusetas.click/yopal
- **OpenStreetMap:** streets, crossings, landmarks and bus stops.
- **Tariff study in Decreto 099 of 2024:** [90 trip times on route 8](../research/route8-observed-travel-times.csv).

| File | Contents |
|---|---|
| `routes.csv` | Routes with the numbers of the decree |
| `stops.csv` | Stops. `osm-…` is a stop in OpenStreetMap, `i-…` stands at the new hospital, `e-…` is an estimate |
| `patterns.csv` | Stop order per route, with the distance along the line in metres, the run time in seconds and the headsign from that stop |
| `shapes.csv` | Route lines |
| `service.csv` | Service hours and headway per route and day type |

## How it was made

- **Lines:** calculated over the streets of OpenStreetMap, from crossing to crossing in the order of the decree. No line goes against a one-way street. The maps on InfoBusetas were used to check the result. The feed follows them on routes 3, 6, 10 and 13, where the decree is out of date. No line was copied from that website.
- **Loops:** every route is one loop. The headsign changes at the new hospital (2, 8, 9 and 13) or at the point furthest from the start (3, 6 and 10).
- **Stops:** placed just before a crossing, 200 to 460 metres apart in town and 300 to 800 metres on the roads outside it. Routes on the same street share their stops.
- **Names:** the crossing, or the street with the nearest neighbourhood. A landmark is in brackets when it is close.
- **Corrected street names:** OpenStreetMap has Carrera 46 where the decree has Calle 46. The feed uses Calle 46.

Older research and scripts are in the repository history up to commit `4233e3a`.
