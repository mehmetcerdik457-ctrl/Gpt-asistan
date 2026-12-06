import io
import json
import urllib.error
import unittest
from server.play_catalog_probe import probe, PACKAGE


class Response(io.BytesIO):
    status = 200


def response(data):
    return Response(json.dumps(data).encode())


class CatalogTests(unittest.TestCase):
    def test_two_pages_with_offers_and_prices(self):
        calls = []
        def open_request(req, timeout):
            calls.append(req.full_url)
            self.assertEqual(req.get_method(), 'GET')
            self.assertEqual(req.get_header('Authorization'), 'Bearer test-only')
            self.assertTrue(req.full_url.startswith('https://androidpublisher.googleapis.com/androidpublisher/v3/applications/' + PACKAGE + '/subscriptions'))
            if '/offers' in req.full_url:
                return response({'subscriptionOffers':[{'packageName':PACKAGE,'productId':'fixture_month','basePlanId':'monthly','offerId':'trial','state':'ACTIVE'}]})
            if 'pageToken=' in req.full_url:
                return response({'subscriptions':[]})
            return response({'subscriptions':[{'packageName':PACKAGE,'productId':'fixture_month','basePlans':[{'basePlanId':'monthly','state':'ACTIVE','autoRenewingBasePlanType':{'billingPeriodDuration':'P1M'},'regionalConfigs':[{'regionCode':'TR','newSubscriberAvailability':True,'price':{'currencyCode':'TRY','units':'100','nanos':0}}]}]}], 'nextPageToken':'next'})
        result = probe('test-only', opener=open_request, expected_products=['fixture_month'])
        self.assertEqual(result['status'], 'CATALOG_READ')
        self.assertEqual(result['products'][0]['plans'][0]['regions'][0]['price']['units'],'100')
        self.assertEqual(result['products'][0]['plans'][0]['offers'][0]['offer_id'],'trial')
        self.assertEqual(result['missing_configured_products'],[])
        self.assertEqual(len(calls),3)
        self.assertFalse(result['production_accepted'])
        self.assertNotIn('test-only',json.dumps(result))

    def test_permission_denied_is_not_empty_catalog(self):
        def deny(req, timeout):
            raise urllib.error.HTTPError(req.full_url,403,'PRIVATE_BODY_TOKEN',{},io.BytesIO(b'PRIVATE_BODY_TOKEN'))
        result=probe('test-only',opener=deny)
        self.assertEqual((result['status'],result['code'],result['http_status']),('BLOCKED','PLAY_HTTP_403',403))
        self.assertNotIn('PRIVATE_BODY_TOKEN',json.dumps(result))

    def test_empty_catalog_is_distinct(self):
        result=probe('test-only',opener=lambda *a,**kw: response({}),expected_products=['fixture'])
        self.assertEqual(result['status'],'CATALOG_EMPTY')
        self.assertEqual(result['missing_configured_products'],['fixture'])

    def test_foreign_package_rejected(self):
        result=probe('test-only',opener=lambda *a,**kw: response({'subscriptions':[{'packageName':'com.codespaceapps.aichat','productId':'fixture','basePlans':[]}]}))
        self.assertEqual((result['status'],result['code']),('BLOCKED','CATALOG_INVALID_RESPONSE'))

    def test_repeated_page_token_fails_closed(self):
        result=probe('test-only',opener=lambda *a,**kw: response({'nextPageToken':'same'}))
        self.assertEqual((result['status'],result['code']),('BLOCKED','CATALOG_PAGINATION_DENIED'))

    def test_invalid_token_never_sends(self):
        def never(*a,**kw):
            raise AssertionError('network not allowed')
        result=probe('bad\nheader',opener=never)
        self.assertEqual(result['code'],'INVALID_SERVER_CREDENTIAL')

    def test_catalogue_read_does_not_mean_configured_products_ready(self):
        result=probe('test-only', opener=lambda *a,**kw: response({'subscriptions': []}), expected_products=['fixture'])
        self.assertEqual(result['catalogue_readiness'], 'MISSING_CONFIGURED_PRODUCTS')
        self.assertFalse(result['catalogue_ready'])

    def test_existing_product_without_sellable_plan_is_not_ready(self):
        def open_request(req, timeout):
            if '/offers' in req.full_url:
                return response({})
            return response({'subscriptions':[{'packageName':PACKAGE,'productId':'fixture','basePlans':[{'basePlanId':'monthly','state':'DRAFT','regionalConfigs':[]}]}]})
        result=probe('test-only', opener=open_request, expected_products=['fixture'])
        self.assertEqual(result['catalogue_readiness'], 'NO_ACTIVE_PRICED_PLAN')
        self.assertEqual(result['unavailable_configured_products'], ['fixture'])
        self.assertFalse(result['catalogue_ready'])

    def test_no_configured_products_is_not_ready(self):
        result=probe('test-only', opener=lambda *a,**kw: response({}))
        self.assertEqual(result['catalogue_readiness'], 'PRODUCTS_NOT_CONFIGURED')
        self.assertFalse(result['catalogue_ready'])

    def test_ready_only_for_active_plan_with_regional_price(self):
        def open_request(req, timeout):
            if '/offers' in req.full_url:
                return response({})
            return response({'subscriptions':[{'packageName':PACKAGE,'productId':'fixture','basePlans':[{'basePlanId':'monthly','state':'ACTIVE','autoRenewingBasePlanType':{'billingPeriodDuration':'P1M'},'regionalConfigs':[{'regionCode':'TR','newSubscriberAvailability':True,'price':{'currencyCode':'TRY','units':'100','nanos':0}}]}]}]})
        result=probe('test-only', opener=open_request, expected_products=['fixture'])
        self.assertEqual(result['catalogue_readiness'], 'CONFIGURED_PRODUCTS_HAVE_ACTIVE_PRICED_PLAN')
        self.assertTrue(result['catalogue_ready'])
        self.assertFalse(result['production_accepted'])
        self.assertFalse(result['live_purchase_verified'])
