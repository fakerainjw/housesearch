import os
import sys, json, urllib.parse
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import requests

CASE = sys.argv[1]
BODIES = {
 "authkey": ('<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>SERVICE ERROR</errMsg>'
   '<returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg>'
   '<returnReasonCode>30</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>', 200),
 "quota": ('<OpenAPI_ServiceResponse><cmmMsgHeader>'
   '<returnAuthMsg>LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR</returnAuthMsg>'
   '<returnReasonCode>22</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>', 200),
 "html": ('<html><body>Service unavailable</body></html>', 200),
}
body, status = BODIES[CASE]

class R:
    def __init__(s, t, st): s.text, s.status_code, s.headers = t, st, {}
    def raise_for_status(s):
        if s.status_code >= 400: raise requests.HTTPError(f"HTTP {s.status_code}")

def fake_get(url, params=None, headers=None, timeout=None, **kw):
    if urllib.parse.urlparse(url).netloc == "dapi.kakao.com":
        return R('{"errorType":"AccessDeniedError","message":"invalid app key"}', 401)
    return R(body, status)

requests.get = fake_get
import main
sys.argv = ["main.py"] + sys.argv[2:]
main.main()
