import json
import os
import unittest
from unittest.mock import patch, MagicMock
from server import gateway

class CometProviderTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"KRAL_AI_PROVIDER":"cometapi","COMETAPI_API_KEY":"test-secret-comet","COMETAPI_ALLOWED_MODELS":"model-a,model-b"}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_provider_default_and_opt_in(self):
        self.assertIsInstance(gateway.configured_provider(), gateway.CometAPIProvider)
        with patch.dict(os.environ, {"KRAL_AI_PROVIDER":"openai"}):
            self.assertIs(type(gateway.configured_provider()), gateway.OpenAIProvider)

    def test_allowlist_and_missing_key(self):
        p = gateway.CometAPIProvider()
        self.assertEqual(p.candidates(), ("model-a","model-b"))
        with self.assertRaises(gateway.Denied):
            p.reply("unlisted", "test")
        with patch.dict(os.environ, {"COMETAPI_API_KEY":""}):
            self.assertFalse(p.configured())
            with self.assertRaises(gateway.Denied):
                p.reply("model-a", "test")

    @patch("server.gateway.urllib.request.build_opener")
    def test_chat_contract(self, opener):
        response = MagicMock()
        response.status = 200
        response.headers = {"x-request-id":"req_1"}
        response.read.return_value = json.dumps({"id":"chatcmpl_1","model":"model-a","choices":[{"finish_reason":"stop","message":{"content":"Merhaba"}}]}).encode()
        opener.return_value.open.return_value.__enter__.return_value = response
        text, model, _, meta = gateway.CometAPIProvider().reply_with_metadata("model-a","test",probe=True)
        self.assertEqual((text,model,meta["response_id"]),("Merhaba","model-a","chatcmpl_1"))
        req = opener.return_value.open.call_args.args[0]
        self.assertEqual(req.full_url,"https://api.cometapi.com/v1/chat/completions")
        self.assertEqual(json.loads(req.data)["max_tokens"],64)
        self.assertEqual(req.get_header("Authorization"),"Bearer test-secret-comet")
        response.read.return_value = json.dumps({"id":"chatcmpl_1","model":"model-a","choices":[{"finish_reason":"stop","message":{"content":"test-secret-comet"}}]}).encode()
        with self.assertRaises(gateway.Denied):
            gateway.CometAPIProvider().reply("model-a","test")

    def test_invalid_provider_and_capacity(self):
        with patch.dict(os.environ, {"KRAL_AI_PROVIDER":"unknown"}):
            with self.assertRaises(gateway.Denied):
                gateway.configured_provider()
        with patch.dict(os.environ, {"COMETAPI_ALLOWED_MODELS":"a,b,c,d,e"}):
            with self.assertRaises(gateway.Denied):
                gateway.CometAPIProvider().candidates()

if __name__ == "__main__":
    unittest.main()
