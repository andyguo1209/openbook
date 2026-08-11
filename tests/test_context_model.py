import ssl
import unittest

from context_model import create_ssl_context


class SSLContextTests(unittest.TestCase):
    def test_context_keeps_certificate_verification_enabled(self):
        context = create_ssl_context()
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)


if __name__ == "__main__":
    unittest.main()
