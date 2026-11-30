"""Regional checkout decision; no external checkout or entitlement grant.

Only trusted server-side region and current marketplace eligibility evidence
may populate these arguments. This is not a sanctions screening service.
"""


def payment_channel(country, *, country_verified=False, play_allowed=False):
    if country_verified is not True or play_allowed is not True:
        return 'FREE_ONLY'
    if not isinstance(country, str) or len(country) != 2 or not country.isascii() or not country.isalpha() or not country.isupper():
        return 'FREE_ONLY'
    if country in {'RU', 'ZZ', 'XX'}:
        return 'FREE_ONLY'
    return 'PLAY'
