# APRS GPX Mover

Objects that move along the routes of a GPX file - runners in a race, a parade, a bike tour, a support vehicle -
sent as **APRS objects** through **APRS & Packet** and its [objects API](../docs/API.md). It runs next to the app,
on the same platforms: Linux, Windows, macOS, Android, iOS, or as a web page.

- **Load a GPX file**: each track and route in it is a way an object can follow. Its waypoints near a route (within
  250 m) are the places along it; named route points are too. A waypoint the route passes twice (an out-and-back
  course, a lap) is known at both passes. They are numbered in the order the route first reaches them (1. Start,
  2. Aid 1, ...): the number is on the map, on the cards and in the lists.
- **Add objects**: a name (1-9 characters: the APRS object's name), the route, a speed (km/h, mph, knots) or a pace
  (min/km, min/mi, as `5:30`), the APRS symbol, a comment. As many as you like, on as many routes as you like.
  One tap fills in a typical **lead or tail** (sweep) of a club run or an organized ride - speed, symbol, comment
  and a name (LEADRUN, TAILRUN, LEADBIKE, TAILBIKE; LEADRUN2... when taken), in miles or kilometres as the unit
  chosen:

  | | miles | kilometres |
  |---|---|---|
  | Lead runner | 6:00 min/mi | 3:45 min/km |
  | Tail runner / sweep | 15:00 min/mi | 9:20 min/km |
  | Lead cyclist | 18 mph | 30 km/h |
  | Tail cyclist / sweep | 10 mph | 16 km/h |

  They are a start: the first waypoint report corrects the speed to the real one. Changing the unit converts the
  speed typed.
- **Start** (the play button) (or *start all*, for a mass start): it moves along its route at its pace. While it moves, its position
  goes to the app every minute (Settings: 15 s to 10 min), and the app sends it on the air and to APRS-IS. At the end
  of the route it stops; paused or finished, the app keeps repeating it on its own schedule.
- **It is at a waypoint** (the flag button on its card, or tap the waypoint on the map with the object selected):
  the object is moved there and goes on along the route from there, and **its speed becomes its real average** -
  the distance from where it started to that waypoint, over the time it has been moving (pauses left out). An
  aid-station report ("bib 101 just went through Aid 1") keeps the object honest.
- The map shows the routes, their waypoints, each object where it is now (an arrow along its way when it moves),
  and the way the selected one has gone. The card shows how far, its speed, the time to the end and the next
  waypoint.
- **Remove** an object: it can also be deleted in the app (sent as killed: off the maps).

## Setting it up

1. In APRS & Packet: **Settings > API for other programs > Allow the objects' API**, **Save**, and copy the key.
   For the mover on another device (a phone, a tablet), choose *Also from other computers in the network*.
2. In the mover: **Settings** (the gear button): the app's address (`http://127.0.0.1:8765` on the same computer,
   `http://<computer>:8765` from another one) and the key. **Test** asks the app for its status.

A dot at the top says how it goes: green - connected, transmitting; orange - transmitting is off in the app (only
the internet); red - the app does not answer or refused (the reason next to it).

## Running it

```sh
./run.sh                       # the window
./run.sh race.gpx bike.gpx     # with routes loaded
./run.sh --web --port 8550     # as a web page
./run.sh --rebuild             # make its environment again from scratch
```

`run.bat` does the same on Windows. The first time it makes a Python environment of its own (`.venv`, in this
folder) and installs the mover in it, which takes a minute; after that it starts at once, and installs again only
when `pyproject.toml` changed. The first start also downloads Flet's desktop client, once.

It needs Python 3.10 or newer (Flet does) and finds one by itself: 3.12 first, Homebrew's too. On a Mac the
`python3` that comes with the system (or Xcode) is 3.9; if there is no newer one, `brew install python@3.12`. To
name one: `PYTHON=/path/to/python3.12 ./run.sh`.

By hand, the same: `python3.12 -m venv .venv`, `.venv/bin/pip install -e ".[desktop]"` (`".[desktop,web]"` for
the web page), `.venv/bin/aprs-gpx-mover`.

As a web page (e.g. on the Raspberry Pi with the station server), each browser tab is a mover of its own, with its
own objects, yet they keep their routes and objects in the same file: use one.

Apps for phones and computers, as for APRS & Packet: `flet build apk` (Android), `flet build ipa` (iOS),
`flet build macos`, `flet build windows`, `flet build linux`.

## Good to know

- **Every position goes on the air.** On a shared radio channel send no more often than needed: five objects every
  minute are five packets a minute. *Sent: internet* keeps them off the radio.
- The objects run while the mover runs. On a phone, keep it open: in the background the phone may stop it.
- **Everything is kept between runs**: the settings, the GPX files loaded (a copy of each, so the original may
  move), which routes are shown, and every object with where it is. A moving object keeps moving while the mover
  is closed: started again, it is where it would be had the mover never stopped (and sends that at once). A
  file loaded again that is there already is not loaded twice.
- Closing the mover leaves the objects in the app where they were last sent; the app goes on repeating them until
  they are deleted there (or here with *Remove*).
- Where it keeps them: `settings.json` (with the key), `session.json` and `gpx/` in its data folder -
  `~/Library/Application Support/aprs-gpx-mover` on a Mac, `~/.config/aprs-gpx-mover` on Linux,
  `%APPDATA%\aprs-gpx-mover` on Windows (the app's own storage on a phone). Delete `session.json` to start
  afresh.

## Tests

```sh
.venv/bin/python -m unittest discover -s tests
```

The GPX routes, the moving objects and the API client (against a small fake API): no Flet needed.
