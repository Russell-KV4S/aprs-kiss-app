"""Where this copy of the app comes from; the release workflow writes "play" into the Google Play build.

Google Play does not allow an app to update itself from elsewhere, so that build has no new-version
check and no download of the .apk: Google Play updates it.
"""

CHANNEL = "github"

# The public contact e-mail (Google Play shows the same one): where "Report" in the ⋮ menus writes to. Empty: no
# Report there – then the Google Play build must not go out (packaging/play/README.cs.md).
CONTACT = "michal.siman@gmail.com"

PRIVACY_URL = "https://aprs.ok1sim.cz/privacy.html"


def store_updates() -> bool:
    """True when a store (Google Play) installs the updates, not the app itself."""
    return CHANNEL == "play"
