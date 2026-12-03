# APRS and packet over HF with Data2G

*Česky: [DATA2G.cs.md](DATA2G.cs.md)*

[Data2G](https://github.com/arodland/Data2G) is a free, open-source data modem for HF (it works on FM too):
OFDM, strong error correction, up to 6400 bit/s on a good channel, and a robust mode for poor ones. It runs on
its own, with the radio on a sound card (a DigiRig, a SignaLink, the radio's USB audio…), and offers the two
interfaces APRS & Packet already speaks:

| Data2G | Port | In APRS & Packet | For |
|---|---|---|---|
| KISS TNC over TCP | 8100 | Settings › TNC: *Data2G (HF)* | APRS (positions, messages, objects, bulletins) |
| VARA-compatible | 8300 / 8301 | Settings › VARA · Data2G: *Fill in Data2G* | connected sessions in the Terminal (a BBS, keyboard chat) |

**Both stations need Data2G** – its signal is its own: it does not talk to VARA, to 300-baud HF packet or to
Direwolf.

Tried: two Data2G modems (0.5.3) joined by audio pipes, an APRS & Packet on each – a position arrived in about
5 s, a message with its acknowledgement in about 9 s, a connected session sent text both ways and ended
cleanly. Not yet tried by us on the air.

## 1. Install and set up Data2G

1. Download it from its [releases](https://github.com/arodland/Data2G/releases/latest): Windows, macOS,
   Linux (x86-64, and the Raspberry Pi with a **64-bit** system – a Pi 4 copes, a Pi 5 has room to spare).
2. Start **Data2G-GUI**, pick the sound card and how the radio is keyed (CAT, a serial line, CM108 or VOX), and
   type your callsign. Its [user's guide](https://github.com/arodland/Data2G/blob/main/docs/user-guide.md) goes
   through it radio by radio. On a Raspberry Pi without a screen use `data2g-host` (the same, from the command
   line) or `data2g-web` (its settings in a browser).
3. Leave its ports as they are (8100 and 8300) unless something else uses them. They have no password: keep them
   on `127.0.0.1` (this computer) unless you need them from the network.

## 2. APRS over Data2G

**Settings › TNC**: connection *TCP*, tap **Data2G (HF)** (fills in `127.0.0.1` and `8100`), **Save**. The TNC lamp
goes green when the app is connected to Data2G; switch transmitting on. Everything APRS then goes through Data2G.

- Use a path without digipeaters (clear *Path* in Settings › Station, or `WIDE1-1` at most): there are few HF
  APRS digipeaters, and none running Data2G yet.
- Agree on a frequency with the other stations. Keep off VARA's and others' calling frequencies.

## 3. Terminal sessions over Data2G

**Settings › VARA · Data2G**: tap **Fill in Data2G** (`127.0.0.1`, `8300`), **Save**. In the Terminal choose
*Connection: VARA* and connect to the other station's callsign.

## 3a. Files and the packet chat over Data2G or VARA

- **Files**: Files › *Connection* **VARA · Data2G** sends the file (YAPP) through the VARA port's session instead of
  AX.25 packet – the modem checks every block and repeats what did not arrive, much faster than 1200 Bd packet.
  The other station needs *Accept files* on (the app then answers VARA's connect requests: `LISTEN ON`).
  The same works with VARA FM and VARA HF.
- **Packet chat** (and APRS) go through the KISS port: Settings › TNC › *Data2G (HF)*, or *VARA FM (KISS)* for VARA
  FM's own KISS port (check its number in VARA FM: Settings › VARA Setup › KISS port).

## 4. Winlink

Data2G works with the Pat Winlink client as "VARA HF", station to station (no Winlink gateway runs Data2G yet).
Winlink over VARA in APRS & Packet itself is planned.
