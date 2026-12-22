"""Offline candidate smoke with both production-bundled references and real Node."""
from pathlib import Path
import os
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pvpoke_meta_investment as investment
import pvpoke_meta_investment_source as source


def main():
    targets = {
        "great": {"kind": "new_species", "species": "clefable", "baseline": {"species": "wigglytuff"}},
        "great_mega": {"kind": "mega", "species": "sableye_mega"},
    }
    with (TemporaryDirectory(prefix="investment_smoke_") as root,
          patch.dict(os.environ, {"PVP_ENGINE": "direct",
                                  "PVP_META_INVESTMENT_WORKER_ENABLED": "1",
                                  "PVP_META_INVESTMENT_BUNDLED_ONLY": "1"}),
          patch.object(source.engine, "urlget", side_effect=AssertionError("unexpected upstream I/O")) as fetch):
        work = Path(root)
        initial = source.catalog_response(work, investment.LEAGUES, [], {})
        assert {item["league"] for item in initial["meta"]} == set(targets)
        catalog, species, cpms, game = source.load_context(work)
        prior_commit, previous = source.previous_moves(work)
        assert previous and prior_commit != game.source_version
        for league, target in targets.items():
            meta = next(row for row in initial["meta"] if row["league"] == league)
            args = {"league": league, "meta_preset_id": meta["id"],
                    "meta_sha256": meta["sha256"], "targets": [target]}
            report = investment.evaluate(args, investment.InvestmentBuilder(work), None,
                                         catalog=catalog, species=species, cpms=cpms, engine=game, work=work)
            item = report["items"][0]
            assert item["status"] == "evaluated", item.get("reason")
            assert len(item["matchups"]) == report["meta"]["rows_used"] * len(investment.SHIELDS)
            print(f"{league} seed and direct matrix passed: {len(item['matchups'])} rows")
        fetch.assert_not_called()


if __name__ == "__main__":
    main()
