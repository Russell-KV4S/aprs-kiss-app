# MesNet upstream

> An independent implementation: not developed or endorsed by IA5KRO. Compatibility with HAM Radio Control is
> provided "as is", without any guarantee. MesNet by IA5KRO Alessandro, who agreed to this implementation
> (6 Dec 2026) on these terms.

Our MesNet chat (`src/aprs_kiss_core/mesnet.py`) follows the official **MesNet protocol specification** by IA5KRO
Alessandro (CC BY 4.0):

- the specification: <https://github.com/ia5krohrc/mesnet-protocol> (`MESNET-PROTOCOL.md`, `CHANGELOG.md`,
  reference WAV recordings and `recordings/frames.json`)
- our fork: <https://github.com/michalsiman/mesnet-protocol>
- the reference program: HAM Radio Control, <https://sourceforge.net/projects/hamradio-control/> (GPLv3; we use
  none of its code)

Specification version followed: **1.0**

The workflow `.github/workflows/mesnet-upstream.yml` reads the specification's CHANGELOG every Monday and opens an
issue when a newer specification version is listed there. Then: read the changelog entry and the changed sections,
bring `mesnet.py` and its tests (`tests/test_mesnet.py`, which also decodes the reference frames) up to date, and
change the version above – that closes the watch until the next version. Unclear points go as an issue to the
specification's repository.

Compatibility profile for KISS TNC implementations (specification section 9) – what we do: messages `M` (DEFLATE,
ack flag), acks `A` of 1–3 payload bytes accepted, ours `A` + id only (no "unknown" SNR value exists) and never the
flags byte (bit 0 = robust modes supported); presence `P` with the locator; `Q` answered with `R` code 0 (files
declined); one digipeater with route learning; the emoji codes of Appendix A; unknown types, reserved flag bits and
extra trailing bytes ignored. What we do not: the robust 4-FSK profiles (62/151/301: their own modem), file
transfer (`F`, `D`, `K`, `X`), adaptive speed, SNR reports (a KISS TNC does not give the SNR).

On HF, HAM Radio Control with adaptive speed sends CQ and group messages at 62 Bd and starts at 62 Bd with a
station not heard for an hour: its users should fix 300 Bd to work a KISS TNC station. FM is not affected.
