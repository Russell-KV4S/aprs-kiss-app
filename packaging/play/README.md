# Google Play – what is ready and what is left

The app is **not** on Google Play yet. The step-by-step guide (the account, the signing key, every form with its
answers, the closed test with 12 testers for 14 days) is in [README.cs.md](README.cs.md), in Czech.

- `aprs-kiss-X.Y.Z-google-play.aab` is attached to each GitHub release. That build does not update itself
  (`src/aprs_kiss_app/distribution.py`), does not ask to install packages and is not an Android TV app.
- `check_aab.py` reads the finished bundle: the exact list of permissions, target SDK, 16 KB pages, signature. A bundle
  that fails is left out of the release. A new permission has to be added there, to the privacy policy and to the Data
  safety answers.
- In the app: terms accepted at the first start, blocking and reporting a station (`block_ui.py`), the location
  disclosure before Android's own question (`phone_gps.py`), the privacy policy in *About*.
- Privacy policy: https://aprs.ok1sim.cz/privacy.html (`packaging/flatpak/site/privacy.html`).
- Store listing: `listing-en.txt`, `listing-cs.txt`, `icon-512.png`, `feature-graphic-1024x500.png`, `screenshots/`.
- The public contact e-mail is `CONTACT` in `distribution.py` and in the privacy policy; use the same in Play Console.
