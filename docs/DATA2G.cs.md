# APRS a packet na KV přes Data2G

*English: [DATA2G.md](DATA2G.md)*

[Data2G](https://github.com/arodland/Data2G) je volný open-source datový modem pro KV (funguje i na FM):
OFDM, silná oprava chyb, až 6400 bit/s na dobrém kanálu a odolný režim pro špatné podmínky. Běží samostatně,
s rádiem na zvukové kartě (DigiRig, SignaLink, USB audio rádia…), a nabízí dvě rozhraní, která APRS & Packet
už umí:

| Data2G | Port | V APRS & Packet | K čemu |
|---|---|---|---|
| KISS TNC přes TCP | 8100 | Nastavení › TNC: *Data2G (KV)* | APRS (polohy, zprávy, objekty, bulletiny) |
| kompatibilní s VARA | 8300 / 8301 | Nastavení › VARA · Data2G: *Vyplnit pro Data2G* | spojení v Terminálu (BBS, klávesnicový chat) |

**Data2G potřebují obě stanice** – jeho signál je vlastní: nedomluví se s VARA, s 300Bd KV packetem ani
s Direwolfem.

Vyzkoušeno: dva modemy Data2G (0.5.3) propojené zvukovými rourami, na každém APRS & Packet – poloha dorazila
za asi 5 s, zpráva i s potvrzením za asi 9 s, spojení poslalo text oběma směry a čistě se ukončilo. Na pásmu
jsme to zatím nezkoušeli.

## 1. Instalace a nastavení Data2G

1. Stáhni ho z jeho [vydání](https://github.com/arodland/Data2G/releases/latest): Windows, macOS, Linux
   (x86-64, a Raspberry Pi s **64bitovým** systémem – Pi 4 stačí, Pi 5 má rezervu).
2. Spusť **Data2G-GUI**, vyber zvukovou kartu a klíčování rádia (CAT, sériová linka, CM108 nebo VOX) a napiš
   svou značku. Jeho [příručka](https://github.com/arodland/Data2G/blob/main/docs/user-guide.md) to projde
   rádio po rádiu. Na Raspberry Pi bez obrazovky použij `data2g-host` (totéž z příkazové řádky) nebo
   `data2g-web` (nastavení v prohlížeči).
3. Porty nech, jak jsou (8100 a 8300), pokud je nepoužívá něco jiného. Nemají heslo: nech je na `127.0.0.1`
   (jen tento počítač), pokud je nepotřebuješ ze sítě.

## 2. APRS přes Data2G

**Nastavení › TNC**: připojení *TCP*, klepni na **Data2G (KV)** (vyplní `127.0.0.1` a `8100`), **Uložit**.
Kontrolka TNC zezelená, jakmile je aplikace připojená k Data2G; zapni vysílání. Celé APRS pak jde přes Data2G.

- Použij cestu bez digipeaterů (vymaž *Cestu* v Nastavení › Připojení k TNC, nebo nejvýš `WIDE1-1`): KV APRS
  digipeaterů je málo a s Data2G zatím žádný.
- Domluv se s ostatními na kmitočtu. Vyhni se volacím kmitočtům VARA a jiných provozů.

## 3. Spojení v Terminálu přes Data2G

**Nastavení › VARA · Data2G**: klepni na **Vyplnit pro Data2G** (`127.0.0.1`, `8300`), **Uložit**. V Terminálu
zvol *Připojení: VARA* a připoj se na značku druhé stanice.

## 3a. Soubory a packet chat přes Data2G nebo VARA

- **Soubory**: Soubory › *Spojení* **VARA · Data2G** pošle soubor (YAPP) přes spojení na VARA portu místo AX.25
  packetu – modem sám kontroluje každý blok a opakuje, co nedošlo, a je mnohem rychlejší než 1200Bd packet.
  Druhá stanice musí mít zapnuté *Přijímat soubory* (aplikace pak přijímá žádosti o spojení přes VARA:
  `LISTEN ON`). Stejně to funguje s VARA FM i VARA HF.
- **Packet chat** (i APRS) jde přes KISS port: Nastavení › TNC › *Data2G (KV)*, nebo *VARA FM (KISS)* pro vlastní
  KISS port VARA FM (jeho číslo zkontroluj ve VARA FM: Settings › VARA Setup › KISS port).

## 4. Winlink

Data2G funguje s klientem Pat jako „VARA HF“, stanice se stanicí (Winlink brána s Data2G zatím neběží).
Winlink přes VARA přímo v APRS & Packet je v plánu.
