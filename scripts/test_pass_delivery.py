"""A fresh pass goes straight into the one-use merge gate."""
import json
import subprocess
import unittest
from unittest.mock import patch

import merge_gate
from test_merge_gate import BASE, HEAD, PASS


class PassDelivery(unittest.TestCase):
    def setUp(self):
        self.context = "1"*64
        self.body = PASS.format(context=self.context)
        self.admission = dict(pr=2, main=BASE, head=HEAD, review_context=self.context,
                              task="independent-review-before-merge")
        self.snapshot = self.enterContext(patch.object(merge_gate.factory,"snapshot",
                                                        return_value=self.admission))
        self.enterContext(patch.object(merge_gate.factory,"gh",return_value={"login":"Sanghvimanav"}))
        self.post = self.enterContext(patch.object(subprocess,"run"))
        self.merge = self.enterContext(patch.object(merge_gate,"merge"))

    def submit(self):
        merge_gate.publish_and_merge(2, BASE, HEAD, self.context, self.body)

    def test_direct_handoff(self):
        self.post.return_value.stdout = '99'
        self.submit()
        self.snapshot.assert_called_once_with()
        self.post.assert_called_once()
        self.assertEqual(json.loads(self.post.call_args.kwargs["input"]), {"body":self.body})
        self.merge.assert_called_once_with(2, BASE, HEAD, 99, self.context)

    def test_mismatch_before_post(self):
        with self.assertRaises(ValueError):
            merge_gate.publish_and_merge(2, BASE, HEAD, self.context, self.body.replace("pass","owner"))
        self.admission["head"] = BASE
        with self.assertRaises(ValueError):
            self.submit()
        self.post.assert_not_called()

    def test_lost_post_never_retries(self):
        self.post.side_effect = subprocess.TimeoutExpired(["gh"], 45)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.submit()
        self.post.assert_called_once()
        self.merge.assert_not_called()

    def test_rejected_gate_never_retries(self):
        self.post.return_value.stdout = "99"
        self.merge.side_effect = ValueError("stale")
        with self.assertRaises(ValueError):
            self.submit()
        self.post.assert_called_once()
        self.merge.assert_called_once()
