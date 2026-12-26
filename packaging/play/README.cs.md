# Google Play – postup vydání

Aplikace zatím **není** v Google Play. Tady je všechno, co je k tomu potřeba. Pravidla ověřena 27. 12. 2026.

## Co je hotové

- **Balíček** `aprs-kiss-X.Y.Z-google-play.aab` u každého vydání na GitHubu, podepsaný naším klíčem. Od ostatních verzí
  se liší: sám se neaktualizuje, nežádá o instalaci balíčků a nehlásí se jako aplikace pro Android TV.
- **Kontrola balíčku** `check_aab.py` běží při každém vydání: oprávnění, cílový Android 16 (API 36), 16KB stránky,
  podpis. Když něco nesedí, `.aab` se k vydání nepřiloží.
- **Co pravidla chtějí v aplikaci:** souhlas s pravidly při prvním spuštění, blokování a nahlášení stanice, upozornění na
  polohu na pozadí dřív, než se zeptá Android, odkaz na zásady soukromí v *O aplikaci*.
- **Zásady soukromí:** https://aprs.ok1sim.cz/privacy.html (zdroj `packaging/flatpak/site/privacy.html`).
- **Obchod:** `listing-cs.txt`, `listing-en.txt`, `icon-512.png`, `feature-graphic-1024x500.png`, `screenshots/`.

## Než se nahraje první balíček

1. **Veřejný e-mail.** Google ho u aplikace ukazuje a chodí na něj nahlášení stanic. Zapsat do `CONTACT`
   v `src/aprs_kiss_app/distribution.py` a do zásad soukromí. Bez něj v nabídkách chybí *Nahlásit*.
2. **Vydat verzi**, která tyto změny obsahuje (2.16.0 je ještě nemá).
3. **Zásady soukromí** musí být na webu v novém znění (zveřejní se s vydáním).

## Účet a aplikace (Play Console, dělá majitel účtu)

1. Účet na https://play.google.com/console: osobní, jednorázový poplatek 25 USD, ověření totožnosti dokladem a telefonu.
   **Veřejně bude vidět** jméno podle dokladu, země a e-mail pro vývojáře. Celá adresa jen u placených aplikací.
   Status obchodníka (EU): *ne*, aplikace je zdarma a nevýdělečná.
2. **Vytvořit aplikaci:** název *APRS & Packet*, výchozí jazyk angličtina, *Aplikace*, *Zdarma*.
3. **Podpisový klíč – rozhoduje se jednou.** Než se vydá otevřený test nebo produkce: *Podepisování aplikací › Změnit
   klíč* a nahrát kopii **našeho** klíče (`~/.config/aprs-kiss/android-release.jks`, alias `aprs-kiss`) nástrojem, který
   stránka nabídne. Verze z Google Play a z GitHubu pak mají stejný podpis a dají se instalovat přes sebe bez ztráty
   dat. S klíčem od Googlu by uživatel musel aplikaci nejdřív odinstalovat.
4. **Ověření vývojáře Androidu:** v Play Console na stránce *Android developer verification* zkontrolovat, že je balíček
   `io.github.michalsiman.aprs_kiss_app` s naším klíčem zaregistrovaný. Platí i pro `.apk` z GitHubu: v Brazílii,
   Indonésii, Singapuru a Thajsku od 30. 9. 2026, jinde během roku 2027. Bez toho půjde `.apk` nainstalovat jen
   složitější cestou.

## Obsah aplikace – odpovědi

| Formulář | Odpověď |
| --- | --- |
| Zásady soukromí | https://aprs.ok1sim.cz/privacy.html |
| Reklamy | Ne |
| Přístup k aplikaci | Vše dostupné bez přihlášení. Pokyny pro kontrolu níže |
| Cílová skupina | 18 a víc |
| Zpravodajství, zdraví, finance, vládní aplikace | Ne |
| Reklamní ID | Nepoužívá se |
| Hodnocení obsahu | Kategorie *Komunikace*. Uživatelé si můžou psát: **ano**. Sdílí polohu s ostatními: **ano**. Nákupy, násilí, sex, drogy, hazard: ne |

**Pokyny pro kontrolu** (anglicky do *Přístup k aplikaci*):

> No account is needed and no radio is needed. On the first start pick a language, accept the terms, enter the callsign
> N0CALL-7, choose a position, tick only the internet connection (APRS-IS), type the licence sentence shown there and
> finish. The map then fills with real stations. To see the location disclosure: Settings › App › Keep running in the
> background › Save. To block or report a station: Messages › ⋮ at a conversation, or a station's details › More.

### Bezpečnost dat

- Shromažďuje nebo sdílí aplikace údaje? **Ano** (Google za sběr považuje každé odeslání ze zařízení, i když ne k nám).
- Jsou všechny údaje při přenosu šifrované? **Ne** (APRS-IS a rádio šifrované nejsou).
- Můžou uživatelé žádat o smazání? **Ne** (autor žádná data nemá).

| Typ údaje | Shromažďuje | Sdílí | Povinné | Účel |
| --- | --- | --- | --- | --- |
| Přibližná a přesná poloha | ano | ano | volitelné | funkce aplikace |
| ID uživatele (volací značka) | ano | ano | volitelné | funkce aplikace |
| Jiné zprávy v aplikaci (APRS, chat) | ano | ano | volitelné | funkce aplikace |
| Fotky, soubory a dokumenty (posílané přes packet) | ano | ano | volitelné | funkce aplikace |

Nic dalšího: žádné kontakty, diagnostika, reklamy ani identifikátory zařízení. Odeslání, které uživatel sám spustí, by se
jako sdílení uvádět nemuselo; uvádíme ho, protože APRS-IS je veřejná síť.

### Služba na popředí (typ *location*)

- **Použití:** *Background location updates: User-initiated location sharing*.
- **Popis:** *The user switches on "Keep running in the background" and the tracker. The app then keeps sending the user's
  own position (APRS position reports, by radio or to APRS-IS) while driving or walking with the phone locked. A
  notification is shown the whole time; switching the option off or quitting the app ends it.*
- **Když se úloha odloží nebo přeruší:** *Other stations, including those looking after the user's safety at an event,
  stop seeing where the user is, and messages are lost.*
- **Video** (do 30 s, například neveřejné na YouTube): Nastavení › Běžet na pozadí › Uložit → naše upozornění na polohu ›
  Pokračovat → povolení Androidu → spustit tracker → zamknout telefon, ukázat notifikaci → odemknout, poloha na mapě
  se posunula.

`ACCESS_BACKGROUND_LOCATION` nepoužíváme, takže formulář pro polohu na pozadí se nemá objevit. Google ale může službu
posoudit stejně přísně; texty, upozornění i zásady s tím počítají.

**Slabé místo:** když poloha není z GPS telefonu, služba typu *location* drží jen spojení s TNC. Kdyby to Google vytkl,
řešením je druhá služba typu *connectedDevice*.

## Uzavřený test (povinný u nových osobních účtů)

1. *Interní test* hned: až 100 lidí, bez čekání, dobrý na první instalaci z obchodu.
2. *Uzavřený test:* aspoň **12 testerů**, přihlášených **14 dní v kuse**. Kdo se odhlásí a vrátí, počítá se znovu; vzít
   jich proto radši 15–20. Potřebují účet Google a telefon s Androidem 7 nebo novějším.
3. *Požádat o produkční přístup:* Google se ptá, jak test probíhal, co testeři hlásili a co se změnilo, tak si to během
   testu psát. Odpověď bývá do 7 dnů.
4. Produkce: vydat postupně, třeba nejdřív 20 %.

Další verze: vydání na GitHubu → stáhnout `.aab` → nahrát do Play Console. Číslo sestavení roste samo
(2.16.0 → 2016000).
