"""Azure Functions entry point for the licence issuer (Flex Consumption, Python). Sandbox only.

Two routes:

    POST /api/paddle/webhook       Paddle sandbox notifications -> Issuer.handle
    GET  /api/licence/{order_ref}  a freshly signed licence document for a Paddle transaction id

Secrets arrive as app settings that are Key Vault references (docs/product/commercial/issuer-setup.md):
LICENCE_SIGNING_KEY (base64 raw Ed25519 private key), LICENCE_SUBJECT_SALT, PADDLE_WEBHOOK_SECRET.
LICENCE_KEY_ID names the key (default "kf-sandbox-1"). PADDLE_PRICES maps Paddle price ids to products as
JSON, for example {"pri_01...": {"edition": "professional"}}. Storage uses the function app's own account
(its AzureWebJobsStorage connection, or its managed identity with AzureWebJobsStorage__accountName). Nothing secret is logged or returned.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
from functools import lru_cache

import azure.functions as func
from azure.data.tables import TableServiceClient
from azure.identity import DefaultAzureCredential
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from kf_issuer.issuer import Issuer, Product
from kf_issuer.table_store import TableStore

ORDER_REF = re.compile(r"txn_[a-z0-9]{26}")
app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


@lru_cache(maxsize=1)
def issuer() -> Issuer:
    connection = os.environ.get("AzureWebJobsStorage", "")
    if connection.startswith("DefaultEndpointsProtocol") or "AccountKey=" in connection:
        service = TableServiceClient.from_connection_string(connection)
    else:  # identity-based storage: the app's managed identity needs Storage Table Data Contributor
        account = os.environ["AzureWebJobsStorage__accountName"]
        service = TableServiceClient(f"https://{account}.table.core.windows.net", credential=DefaultAzureCredential())
    events = service.create_table_if_not_exists("licenceevents")
    licences = service.create_table_if_not_exists("licences")
    products = {price: Product(**spec) for price, spec in json.loads(os.environ.get("PADDLE_PRICES", "{}")).items()}
    return Issuer(signing_key=Ed25519PrivateKey.from_private_bytes(base64.b64decode(os.environ["LICENCE_SIGNING_KEY"])),
                  key_id=os.environ.get("LICENCE_KEY_ID", "kf-sandbox-1"),
                  webhook_secret=os.environ["PADDLE_WEBHOOK_SECRET"].encode("utf-8"),
                  subject_salt=os.environ["LICENCE_SUBJECT_SALT"].encode("utf-8"),
                  products=products, store=TableStore(events, licences))


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


@app.route(route="paddle/webhook", methods=["POST"])
def paddle_webhook(req: func.HttpRequest) -> func.HttpResponse:
    status, outcome = issuer().handle(dict(req.headers), req.get_body(), _now())
    return func.HttpResponse(outcome, status_code=status)


@app.route(route="licence/{order_ref}", methods=["GET"])
def licence(req: func.HttpRequest) -> func.HttpResponse:
    order_ref = req.route_params.get("order_ref", "")
    if not ORDER_REF.fullmatch(order_ref):
        return func.HttpResponse("not found", status_code=404)
    try:
        document = issuer().document(order_ref, _now())
    except LookupError:
        return func.HttpResponse("not found", status_code=404)
    return func.HttpResponse(document, status_code=200, mimetype="application/json",
                             headers={"Cache-Control": "no-store"})
