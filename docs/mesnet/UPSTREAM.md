# MesNet upstream

> An independent implementation, written from the MesNet technical manual: not developed or endorsed by IA5KRO.
> Compatibility with HAM Radio Control is provided "as is", without any guarantee. MesNet and HAM Radio Control are
> by IA5KRO Alessandro, who agreed to this implementation (6 Dec 2026) on these terms.

Our MesNet chat (`src/aprs_kiss_core/mesnet.py`) follows the MesNet mode of **HAM Radio Control** by IA5KRO
(<https://sourceforge.net/projects/hamradio-control/>, GPLv3). It is written from the author's technical manual
(*MesNet-Manuale-Tecnico*, in the `documenti` folder of each release), not from the program's code.

Checked against: **2.1.20** (2026-12-02)

The workflow `.github/workflows/mesnet-upstream.yml` looks at the project's latest release every Monday and opens
an issue when it is newer than the version above. Then: download the release, read what changed in the manual
(frames, types, acks, timing), bring `mesnet.py` and its tests up to date, and change the version here – that
closes the watch until the next release.

What we do: M (messages, DEFLATE, ack flag), A (acks, the SNR report read), P (presence with locator), Q answered
with R 0 (files declined), routes through one digipeater, emoji codes. What we do not: the robust 4-FSK modes
(62/151/301: they need their own modem), file transfer (F, D, K, X), adaptive speed, SNR reports in our acks (a KISS
TNC does not tell the SNR).

Agreed with the author (6 Dec 2026): ACKs are accepted at 2, 3 or 4 bytes; ours are `A` + id only (no "unknown"
report value exists); we never send the flags byte (bit 0 = robust modes supported). Both sides ignore unknown flags
and extra bytes at the end of a frame. He keeps changes backward compatible and announces them before a release.
