"""Python loads this at start (sitecustomize) in the engine signed-out-pages.test.cjs starts. With
KF_SIGN_IN_LOG set, every interactive sign-in the engine starts is written to that file and refused at
once, so the test can count them and no engine call waits on a sign-in window."""

import os

if os.environ.get("KF_SIGN_IN_LOG"):
    import msal

    def _refuse(self, scopes, *args, **kwargs):
        with open(os.environ["KF_SIGN_IN_LOG"], "a", encoding="utf-8") as log:
            log.write(" ".join(scopes) + "\n")
        return {"error": "kf_test_refused", "error_description": "The test refuses interactive sign-ins."}

    msal.PublicClientApplication.acquire_token_interactive = _refuse
