"""HTTP-level local document intake with synthetic charts, no Vertex egress."""
import http.client
import json
import os
from http.server import ThreadingHTTPServer
from threading import Thread
from unittest import TestCase
from unittest.mock import patch
from pvpoke_bridge_core import BridgeError
from test_tournament_gateway import remote
from pvpoke_tournament_doc_intake import document_available
from test_tournament_registry import CAT


def synthetic_pdf():
    inputs = ("Opponent: Fixture local label one",
              "1. Azumarill | Bubble | Ice Beam")
    stream=("BT /F1 14 Tf 50 745 Td (" + inputs[0] + ") Tj 0 -22 Td (" +
            inputs[1] + ") Tj ET").encode()
    records = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    data=b"%PDF-1.4\n"
    offsets=[]
    for i,record in enumerate(records,1):
        offsets.append(len(data))
        data+=str(i).encode()+b" 0 obj\n"+record+b"\nendobj\n"
    xref=len(data)
    data+=b"xref\n0 6\n0000000000 65535 f \n"
    for o in offsets:
        data+=f"{o:010} 00000 n \n".encode()
    return data+f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


class DocumentIntakeHTTP(TestCase):
    def setUp(self):
        self.origin="https://test.example.invalid"
        self.key="test-only-root-"+("a"*32)
        self.enterContext(patch.multiple(remote,API_KEY=self.key,APP_ORIGIN=self.origin))
        self.enterContext(patch.object(remote.Handler,"rate_allowed",return_value=True))
        self.backend=self.enterContext(patch.object(remote,"backend"))
        self.backend.BridgeError=BridgeError
        self.backend._request.return_value=CAT
        self.gateway=self.enterContext(patch.object(remote,"_TOURNAMENT_GATEWAY"))
        self.server=ThreadingHTTPServer(("127.0.0.1",0),remote.Handler)
        self.worker=Thread(target=self.server.serve_forever,daemon=True)
        self.worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.worker.join,2)
        self.addCleanup(self.server.shutdown)

    def request(self,body,**overrides):
        headers={"Content-Type":"application/pdf","Origin":self.origin,
                 "Authorization":"Bearer "+self.key}
        headers.update(overrides)
        c=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=18)
        try:
            c.request("POST","/app-api/tournament-documents",body,headers)
            response=c.getresponse()
            raw=response.read()
            return response.status,json.loads(raw) if raw else None
        finally:
            c.close()

    def test_unauthenticated_and_wrong_origin_do_not_invoke_local_or_vertex(self):
        with patch.object(remote.tournament_documents,"preview_document") as preview:
            self.assertEqual(self.request(b"test",Authorization="")[0],401)
            self.assertEqual(self.request(b"test",Origin="https://outside.invalid")[0],403)
        preview.assert_not_called()
        self.backend.assert_not_called()
        self.gateway.assert_not_called()

    def test_bad_mime_and_size_are_rejected_before_catalog(self):
        with patch.object(remote.tournament_documents,"document_available",return_value=True):
            self.assertEqual(self.request(b"test",**{"Content-Type":"text/plain"})[0],415)
            self.assertEqual(self.request(b"")[0],413)
        self.backend.assert_not_called()

    def test_catalog_connection_failure_has_fixed_private_response(self):
        self.backend._request.side_effect=BridgeError("private internal detail")
        with patch.object(remote.tournament_documents,"document_available",return_value=True):
            status,result=self.request(synthetic_pdf())
        self.assertEqual((status,result),(503,{"error":"catalog_unavailable","manual_available":True}))
        self.gateway.assert_not_called()

    def test_actual_pdf_to_private_drafts_and_canonical_projection(self):
        if not document_available():
            if os.environ.get("REQUIRE_LOCAL_OCR")=="1":
                self.fail("document runtime dependencies must be installed")
            self.skipTest("document runtime dependencies unavailable")
        status,result=self.request(synthetic_pdf())
        self.assertEqual(status,200,result)
        self.assertEqual(result["drafts"][0]["name"],"Fixture local label one")
        self.assertEqual(result["drafts"][0]["slots"][0],dict(species="azumarill",fast="BUBBLE",charged1="ICE_BEAM",charged2=None))
        self.assertNotIn("Fixture local",json.dumps(result["candidates"]))
        self.gateway.assert_not_called()
