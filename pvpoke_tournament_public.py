"""Read public PGTM round-robin scores. No cookies, redirects or private endpoints."""
from html.parser import HTMLParser
from http.client import HTTPSConnection, HTTPException
import re


class _Table(HTMLParser):
    def __init__(self, tournament):
        super().__init__()
        self.prefix = f"/ja/tournaments/{tournament}/matches/"
        self.rows = []
        self.row = self.cell = None
        self.block = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "template", "noscript"):
            self.block += 1
        if self.block:
            return
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = ["", []]
            self.row.append(self.cell)
        elif tag == "a" and self.cell is not None:
            href = dict(attrs).get("href") or ""
            if href.startswith(self.prefix):
                self.cell[1].append(href[len(self.prefix):])

    def handle_data(self, text):
        if not self.block and self.cell is not None:
            self.cell[0] += text

    def handle_endtag(self, tag):
        if tag in ("script", "style", "template", "noscript"):
            self.block = max(0, self.block-1)
        if self.block:
            return
        if tag in ("td", "th"):
            self.cell = None
        elif tag == "tr" and self.row:
            label = self.row[0][0].strip()
            matches = []
            for text, links in self.row[1:]:
                if len(links) != 1 or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", links[0]):
                    continue
                score = re.fullmatch(r"(?:○2-[01]|●[01]-2)", text.strip())
                matches.append([links[0], score[0] if score else None])
            if (matches and 0 < len(label) <= 40 and len(matches) <= 64
                    and len({pair[0] for pair in matches}) == len(matches)):
                self.rows.append(dict(name=label, matches=matches))
            self.row = self.cell = None


def bracket(tournament):
    from pvpoke_tournament_registry import _pgtm_id, Invalid
    tournament = _pgtm_id(tournament)
    conn = HTTPSConnection("www.pg-tournament-manager.com", timeout=8)
    try:
        conn.request("GET", f"/ja/tournaments/{tournament}/bracket", headers={"Accept":"text/html"})
        response = conn.getresponse()
        if response.status != 200 or response.headers.get_content_type() != "text/html":
            raise Invalid("公開大会表を取得できません。保存済み記録やCSVを利用できます。")
        data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise Invalid("公開大会表が大きすぎます。保存済み記録やCSVを利用できます。")
        table = _Table(tournament)
        table.feed(data.decode("utf-8"))
        table.close()
        if not 1 <= len(table.rows) <= 512:
            raise Invalid("対応する公開対戦表が見つかりません。保存済み記録やCSVを利用できます。")
        return {"rows":table.rows}
    except (OSError, HTTPException, UnicodeError):
        raise Invalid("公開大会表に接続できません。入力を残しました。") from None
    finally:
        conn.close()
