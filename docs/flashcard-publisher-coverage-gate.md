# Offline flashcard publisher coverage gate (isolated candidate)

This is a pre-publish verifier only. It neither changes the generator nor authorizes, signs, deploys, or mutates a catalog. The trusted immutable manifest (repository, path, full commit and SHA-256 for all 7 raw sources) and previous catalog must be independently obtained, not supplied by the candidate. A reviewed receipt must be independently authorized; creating a matching receipt is not approval.

Exact published baseline from d95c42b7ef4b169d77f75324953e9d073d44a1ed: catalog SHA-256 927a006bc197be3a02e78b3213d7b91a878e6386d2516abab7dedcf1cf3f5a30, PvPoke 551be0ea72262a7902443c76a31bfe6677c71525 and documented PokeAPI 0b66fb5beb02c82200d9b70a7e6c9aa6bcd8aeb9, whose move-name blob is identical to the independent pin. Verification: 1753 species, 358 moves, ranked 1155/853/410, GL unavailable pyukumuku/unown, 10 preset decks, no unusable preset rows. 13 synthetic tests and 7 mutation rejections on exact full catalog passed locally; no runtime, approval, release, or scheduled event was changed.

Known boundaries: move translations exact; Japanese species labels/aliases structural only. Current publisher does not support a single-charge preset row with empty charged2; fail closed rather than silently dropping it. An upstream release flag alone does not authorize unreleased species/moves: require separately reviewed official availability and validate known public changes. Future changes must explain source-derived deltas and independently authorize the exact candidate/previous hashes and manifest. Keep existing cache, private history/decks, and current publisher unaffected until integration and review.

Test: `PYTHONPATH=. python -m unittest discover -s tests -p test_flashcard_publisher_coverage.py`.
