"""
Created on Dec 15, 2016

@author: n-te
"""

import unittest

from c3tt_rpc_client import C3TTClient


class TestC3TTClient(unittest.TestCase):
    def setUp(self):
        self._client = C3TTClient("<server>", "group", "host", "secret")

    def test_init(self):
        # todo shouldn't this be an _url join?
        assert self._client.url == "<server>/rpc"

    def test_gen_signature_args_empty(self):
        hash_ = self._client._gen_signature("test", [])
        assert (
            hash_ == "bade9edd3a79815d90efbcc6a9719ef098dcc09234f74ef7abf2a1c2f7e1724e"
        )


if __name__ == "__main__":
    # import sys;sys.argv = ['', 'Test.testName']
    unittest.main()
