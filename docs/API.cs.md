# API pro APRS objekty

*English: [API.md](API.md)*

Jiný program může zakládat, měnit, zapínat a mazat [APRS objekty](../README.cs.md), které aplikace vysílá:
seznam převaděčů klubu, deník závodu nebo akce, skript spouštěný v daný čas, domácí automatizace. Běží na
stejném počítači, na Raspberry Pi nebo na serveru a s aplikací mluví přes malé **REST API** (JSON přes HTTP),
popsané standardem **OpenAPI 3.1**.

## Zapnutí

**Nastavení › API pro jiné programy › Povolit API pro objekty**, pak **Uložit**.

- Výchozí stav: dostanou se k němu jen programy na **stejném počítači** (`127.0.0.1`). *Povolit i z jiných
  počítačů v síti* ho otevře do tvé sítě (`0.0.0.0`). Port nepřesměrovávej do internetu.
- Port je **8765**, pokud ho nezměníš.
- Každé volání potřebuje **klíč**, který tam vidíš: `Authorization: Bearer <klíč>`. *Nový klíč* vytvoří jiný;
  starý po uložení přestane platit.
- Běží, dokud běží aplikace: na počítači, na [stanici s Raspberry Pi](RASPBERRY.cs.md) (nejlepší pro něco, co
  má běžet pořád), nebo na telefonu s otevřenou aplikací (či během na pozadí).

## Volání

Adresa je `http://<počítač>:8765/api/v1`.

| Volání | Co dělá |
|---|---|
| `GET /status` | verze aplikace, značka, jestli je zapnuté vysílání, kolik je objektů |
| `GET /objects` | všechny naše objekty |
| `GET /objects/{jméno}` | jeden objekt |
| `PUT /objects/{jméno}` | založí ho, nebo nahradí všechno, co říká (`lat` a `lon` jsou povinné) |
| `PATCH /objects/{jméno}` | změní jen poslaná pole |
| `DELETE /objects/{jméno}` | zmizí z map (několikrát se odešle jako zrušený) a ze seznamu |
| `GET /openapi.json` | celý popis (bez klíče) |

Jméno s mezerou se v adrese píše jako `%20` (`/objects/FIELD%20DAY`).

### Objekt

Pole jsou stejná jako v anglickém návodu ([API.md](API.md#an-object)):

| Pole | |
|---|---|
| `name` | 1–9 znaků ASCII (diakritika se odstraní); v adrese, ne v těle (PATCH může poslat `name` a objekt přejmenovat) |
| `lat`, `lon` | poloha ve stupních |
| `symbol` | APRS symbol, tabulka a kód: `/r` převaděč (výchozí), `/E` akce, `/;` kemp, `/h` nemocnice… |
| `comment` | nejvýš 43 znaků i s kmitočtem |
| `frequency_mhz`, `tone_hz`, `offset_khz` | nepovinné; vysílají se na začátku jako `145.600MHz T088 -060`, což mapy i rádia umí přečíst |
| `via` | `radio`, `internet` nebo `both` |
| `every_minutes` | 5, 10, 15, 30, 60 nebo 120; 5 jen s `via: internet` |
| `start`, `until` | nepovinné, ISO 8601. Samotné datum (`2027-05-10`) znamená od začátku toho dne, u `until` do jeho konce. Čas bez časové zóny je místní čas. `null` ho zruší |
| `enabled` | `false` objekt vypne: odešle se jako zrušený a zůstane v seznamu |
| `state` | jen pro čtení: `on`, `waiting` (před `start`), `off`, `ended` (po `until`) |
| `sent`, `last_sent`, `packet` | jen pro čtení: kolikrát odešel, kdy naposledy, co jde do éteru |

Objekt odejde hned, znovu po 1 a 5 minutách, pak každých `every_minutes`. Před `start` čeká, v `until` se sám
vypne.

### Odpovědi

`200` hotovo, `201` založeno, `204` smazáno, `400` něco je špatně (důvod v `{"error": "…"}`), `401` chybí klíč
nebo je špatný, `404` takový objekt není, `503` neodesláno – vysílání je vypnuté a internet nepřipojený; nic se
nezměnilo.

## Příklady

```sh
KEY=…   # z Nastavení › API
API=http://127.0.0.1:8765/api/v1

# převaděč, vysílaný od 10. května do 12. října
curl -X PUT "$API/objects/OK0BBA" -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"lat": 49.6729, "lon": 13.4561, "frequency_mhz": 145.6, "tone_hz": 88.5, "offset_khz": -600,
       "comment": "Plzen-Krkavec", "start": "2027-05-10", "until": "2027-10-12"}'

# nový komentář
curl -X PATCH "$API/objects/OK0BBA" -H "Authorization: Bearer $KEY" -d '{"comment": "QRT - udrzba"}'

# na chvíli vypnout, později zapnout
curl -X PATCH "$API/objects/OK0BBA" -H "Authorization: Bearer $KEY" -d '{"enabled": false}'
curl -X PATCH "$API/objects/OK0BBA" -H "Authorization: Bearer $KEY" -d '{"enabled": true}'

# všechny, pak jeden smazat
curl "$API/objects" -H "Authorization: Bearer $KEY"
curl -X DELETE "$API/objects/OK0BBA" -H "Authorization: Bearer $KEY"
```

Příklad v Pythonu je v [anglickém návodu](API.md#examples). Popis OpenAPI (`GET /api/v1/openapi.json`) jde
otevřít ve Swagger UI nebo Postmanu, nebo z něj vygenerovat klienta.
