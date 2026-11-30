import unittest
from server.region_policy import payment_channel

class RegionPolicyTest(unittest.TestCase):
    def test_verified_supported_market(self):
        self.assertEqual(payment_channel('TR', country_verified=True, play_allowed=True), 'PLAY')
        self.assertEqual(payment_channel('US', country_verified=True, play_allowed=True), 'PLAY')

    def test_russia_never_routes_to_play_or_unapproved_alternative(self):
        self.assertEqual(payment_channel('RU', country_verified=True, play_allowed=True), 'FREE_ONLY')
        self.assertEqual(payment_channel('RU', country_verified=True, play_allowed=False), 'FREE_ONLY')

    def test_unknown_and_unverified_market(self):
        for country, verified in [(None, True), ('ZZ', True), ('TR', False), ('tr', True)]:
            self.assertEqual(payment_channel(country, country_verified=verified, play_allowed=True), 'FREE_ONLY')

    def test_unsupported_market_has_no_automatic_fallback(self):
        self.assertEqual(payment_channel('DE', country_verified=True, play_allowed=False), 'FREE_ONLY')
        self.assertEqual(payment_channel('DE', country_verified=True, play_allowed='YES'), 'FREE_ONLY')
