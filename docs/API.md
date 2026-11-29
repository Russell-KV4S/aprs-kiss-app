# APRS objects API

*Česky: [API.cs.md](API.cs.md)*

Another program can make, change, switch and delete the [APRS objects](../README.md) the app sends: a club's
list of repeaters, a contest or event logger, a script on a timer, a home-automation system. It runs on the same
computer, a Raspberry Pi or a server, and talks to the app over a small **REST API** (JSON over HTTP),
described by **OpenAPI 3.1**.

## Switching it on

**Settings › API for other programs › Allow the objects' API**, then **Save**.

- By default only programs on **the same computer** can reach it (`127.0.0.1`). *Also from other computers in
  the network* opens it to your network (`0.0.0.0`). Do not forward the port to the internet.
- The port is **8765** unless you change it.
- Every call needs the **key** shown there: `Authorization: Bearer <key>`. *New key* makes another one: the
  old key stops working after Save.
- It runs while the app runs: the desktop app, the [station server on a Raspberry Pi](RASPBERRY.md) (best for
  something that runs all the time), or the phone with the app open (or running in the background).

## Calls

The address is `http://<computer>:8765/api/v1`.

| Call | What it does |
|---|---|
| `GET /status` | the app's version, the callsign, whether transmitting is on, how many objects |
| `GET /objects` | all our objects |
| `GET /objects/{name}` | one object |
| `PUT /objects/{name}` | make it, or replace everything it says (`lat` and `lon` needed) |
| `PATCH /objects/{name}` | change some of it: only the fields sent |
| `DELETE /objects/{name}` | off the maps (sent as killed a few times) and out of the list |
| `GET /openapi.json` | the full description (no key needed) |

A name with a space goes in the address as `%20` (`/objects/FIELD%20DAY`).

### An object

```json
{
  "name": "OK0XYZ",
  "lat": 49.6729,
  "lon": 13.4561,
  "symbol": "/r",
  "comment": "Hill repeater",
  "frequency_mhz": 145.6,
  "tone_hz": 88.5,
  "offset_khz": -600,
  "via": "both",
  "every_minutes": 30,
  "start": "2027-05-10T00:00:00+02:00",
  "until": "2027-10-13T00:00:00+02:00",
  "enabled": true,
  "state": "waiting",
  "sent": 0,
  "last_sent": null,
  "packet": ";OK0XYZ   *101200z4940.37N/01327.37Er145.600MHz T088 -060 Hill repeater"
}
```

| Field | |
|---|---|
| `name` | 1–9 characters, ASCII (accents are dropped); in the address, not in the body (PATCH may send `name` to rename) |
| `lat`, `lon` | the position, degrees |
| `symbol` | the APRS symbol, table and code: `/r` repeater (default), `/E` event, `/;` camp, `/h` hospital… |
| `comment` | up to 43 characters together with the frequency |
| `frequency_mhz`, `tone_hz`, `offset_khz` | optional; sent first as `145.600MHz T088 -060`, which maps and radios read |
| `via` | `radio`, `internet` or `both` |
| `every_minutes` | 5, 10, 15, 30, 60 or 120; 5 only with `via: internet` |
| `start`, `until` | optional, ISO 8601. A date alone (`2027-05-10`) means from the start of that day, or for `until` to its end. A time without a zone is local time. `null` removes it |
| `enabled` | `false` switches it off: sent as killed, kept in the list |
| `state` | read only: `on`, `waiting` (before `start`), `off`, `ended` (after `until`) |
| `sent`, `last_sent`, `packet` | read only: how many copies went out, when the last one, what goes on air |

An object goes out at once, again after 1 and 5 minutes, then every `every_minutes`. Before `start` it waits; at
`until` it switches itself off.

### Answers

`200` done, `201` made, `204` deleted, `400` something is wrong (the reason in `{"error": "…"}`), `401` no key or
a wrong one, `404` no such object, `503` not sent – transmitting is off and the internet is not connected;
nothing changed.

## Examples

```sh
KEY=…   # from Settings › API
API=http://127.0.0.1:8765/api/v1

# a repeater, on the air from 10 May to 12 October
curl -X PUT "$API/objects/OK0XYZ" -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"lat": 49.6729, "lon": 13.4561, "frequency_mhz": 145.6, "tone_hz": 88.5, "offset_khz": -600,
       "comment": "Hill repeater", "start": "2027-05-10", "until": "2027-10-12"}'

# a new comment
curl -X PATCH "$API/objects/OK0XYZ" -H "Authorization: Bearer $KEY" -d '{"comment": "QRT for maintenance"}'

# off for now, on again later
curl -X PATCH "$API/objects/OK0XYZ" -H "Authorization: Bearer $KEY" -d '{"enabled": false}'
curl -X PATCH "$API/objects/OK0XYZ" -H "Authorization: Bearer $KEY" -d '{"enabled": true}'

# all of them, then one away
curl "$API/objects" -H "Authorization: Bearer $KEY"
curl -X DELETE "$API/objects/OK0XYZ" -H "Authorization: Bearer $KEY"
```

Python, with nothing but the standard library:

```python
import json, urllib.request

API, KEY = "http://127.0.0.1:8765/api/v1", "…"

def call(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.load(r) if r.status != 204 else None

call("PUT", "/objects/MEET", {"lat": 49.75, "lon": 13.38, "symbol": "/E", "comment": "Club meeting 18:00",
                             "until": "2027-06-01"})
```

The OpenAPI description (`GET /api/v1/openapi.json`) can be opened in Swagger UI or Postman, or used to generate
a client.
