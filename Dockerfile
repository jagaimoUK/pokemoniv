FROM node:22-bookworm-slim@sha256:4b150b48b4116e2a22f2c39cc27025fbf4f153e2078fd3b14d159fdb5c7279da AS node-runtime
FROM python:3.12-slim-trixie@sha256:aa943ce411423c7582288f18707ff66eddcbaeb510502d747a72aeb34f30d159 AS party-portraits
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates webp
COPY tools/build_party_portraits.py /tmp/
RUN python /tmp/build_party_portraits.py

FROM python:3.12-slim-trixie@sha256:aa943ce411423c7582288f18707ff66eddcbaeb510502d747a72aeb34f30d159 AS runtime
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PVP_ENGINE=direct PVP_ALLOW_BROWSER=0
RUN apt-get update && apt-get install -y --no-install-recommends --only-upgrade apt libapt-pkg7.0 libc-bin libc6 zlib1g libzstd1 libssl3t64 openssl openssl-provider-legacy login.defs passwd \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' apt)" ge 3.0.4 \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' zlib1g)" ge '1:1.3.dfsg+really1.3.1-1+deb13u1' \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libzstd1)" ge '1.5.7+dfsg-1+deb13u1' \
    && for pkg in libc-bin libc6; do \
        dpkg --compare-versions "$(dpkg-query -W -f='${Version}' "$pkg")" ge '2.41-12+deb13u6' || exit 1; \
    done \
    && for pkg in libssl3t64 openssl openssl-provider-legacy; do \
        dpkg --compare-versions "$(dpkg-query -W -f='${Version}' "$pkg")" ge '3.5.10-1~deb13u1' || exit 1; \
    done \
    && for pkg in login.defs passwd; do \
        dpkg --compare-versions "$(dpkg-query -W -f='${Version}' "$pkg")" ge '1:4.17.5-0+deb13u1' || exit 1; \
    done \
    && apt-get install -y --no-install-recommends nginx libstdc++6 ca-certificates gosu poppler-utils tesseract-ocr tesseract-ocr-jpn util-linux \
    && tesseract --list-langs 2>/dev/null | grep -qx jpn && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 10001 appuser
COPY --from=node-runtime /usr/local/bin/node /usr/local/bin/node
COPY --from=node-runtime /usr/local/LICENSE /app/vendor/node/LICENSE
WORKDIR /app
COPY requirements.lock /app/requirements.lock
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
# The SDK is only installed in an explicitly requested Vertex build. Runtime
# activation is separately guarded; installing wheels cannot activate it.
ARG PVP_INSTALL_VERTEX_SDK=0
COPY requirements-vertex-runtime.lock /app/requirements-vertex-runtime.lock
RUN case "$PVP_INSTALL_VERTEX_SDK" in \
      0) ;; \
      1) test "$(uname -m)" = x86_64 && pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.lock -r requirements-vertex-runtime.lock && pip check ;; \
      *) exit 1 ;; \
    esac
COPY --from=party-portraits /portraits/ /app/data/pvpoke_runtime/portraits/
COPY *.py /app/
COPY pvpoke_browser_migration.js /app/
COPY practice/fast-count/battle-count.mjs practice/fast-count/battle-sound.mjs practice/fast-count/fast-hit-visual.mjs /app/practice/fast-count/
COPY practice/battle-diagnostics.mjs /app/practice/
COPY tools/cloud_migration_backup.py /app/tools/cloud_migration_backup.py
# Fetch and verify the approved data while building, not on each container start.
RUN python -c "from pathlib import Path; from pvpoke_data_snapshot import install_snapshot, SEED; from pvpoke_batch_v2 import urlget; install_snapshot(SEED, urlget)"
COPY pvpoke_node_matrix.js /app/pvpoke_node_matrix.js
COPY pvpoke_minior_strategy.js /app/pvpoke_minior_strategy.js
COPY pvpoke_battle_policy.js /app/pvpoke_battle_policy.js
COPY pvpoke_iv_boundaries.js /app/pvpoke_iv_boundaries.js
COPY pvpoke_sandbox_runner.js pvpoke_observed_native_runner.js /app/
COPY pvpoke_b06_switch_worker.js pvpoke_b06_switch_comparison.js /app/
COPY pvpoke_b05_step_worker.js pvpoke_rl_step_worker.js pvpoke_rl_stateful_native.js pvpoke_rl_team_native.js pvpoke_team_practice_review.js pvpoke_team_battle_scenario_plan.js /app/
COPY pvpoke_rules_shadow.js pvpoke_role_trials.js /app/
COPY pvpoke_practice_forecast.js pvpoke_practice_worker.js pvpoke_practice_cpu.js pvpoke_practice_review.js /app/
COPY pvpoke_party_continuity.js pvpoke_party_cpu.js pvpoke_party_native.js pvpoke_switch_catch_observer.js pvpoke_opponent_paired_analysis.cjs pvpoke_deliberate_wait_sample.cjs pvpoke_party_spectator.js /app/
RUN node -e "if(require('./pvpoke_battle_policy.js').SCHEMA !== 'strategy-detail-v1') process.exit(1)"
COPY flashcards.html flashcards_core.js flashcards_ui.js /app/
COPY pvpoke_battle_video_projection.js pvpoke_battle_video_timeline.js pvpoke_battle_video_local.js /app/
COPY pvpoke_battle_video_visual.js pvpoke_battle_video_review_ui.js /app/
COPY pvpoke_battle_video_team.cjs pvpoke_battle_video_team_ui.js /app/
COPY pvpoke_battle_video_consult.cjs pvpoke_battle_video_consult_ui.js /app/
COPY pvpoke_battle_video_stream.js pvpoke_battle_video_stream_ui.js pvpoke_battle_video_mp4.js /app/
COPY practice/fast-count/index.html practice/fast-count/practice.css practice/fast-count/practice.js /app/practice/fast-count/
COPY pvpoke_party_field.js pvpoke_party_scenarios.js pvpoke_party_workspace.js pvpoke_party_workspace.css pvpoke_party_stock.js pvpoke_party_report.js pvpoke_party_changes.js /app/
COPY pvpoke_party_quality_ui.js pvpoke_party_strategy_ui.js pvpoke_party_input.js pvpoke_tournament_export.js pvpoke_tournament_bo3_ui.js pvpoke_tournament_registry_ui.js pvpoke_tournament_document_ui.js pvpoke_tournament_rehearsal_ui.js pvpoke_tournament_pgtm_ui.js pvpoke_party_spectator_ui.js pvpoke_party_lines_ui.js /app/
COPY pvpoke_tournament_winning_line_ui.js pvpoke_tournament_match_review_ui.js pvpoke_tournament_roles_ui.js /app/
COPY data/flashcard_catalog.json /app/data/flashcard_catalog.json
# Node loads this module at startup for *every* matrix, not just Minior.
# Validate the deployed image here so missing modules cannot reach production.
RUN node -e "const s=require('./pvpoke_minior_strategy.js'); if (s.POLICIES.join(',') !== 'instant,hold,adaptive') process.exit(1)"
COPY vendor/pvpoke /app/vendor/pvpoke
RUN PVP_PVPOKE_SOURCE=/app/vendor/pvpoke node -e "if(typeof require('./pvpoke_party_native.js').createTeamSession !== 'function' || typeof require('./pvpoke_party_continuity.js').evaluatePartyContinuity !== 'function') process.exit(1)"
COPY pvpoke_meta_opponents.csv /app/pvpoke_meta_opponents.csv
# Low-score CP1500 snapshot is a build-time immutable asset, not the Railway /data volume.
COPY data/cp1500_role_scores_20261015.json /app/data/cp1500_role_scores_20261015.json
COPY data/pvpoke_gl_overall_79782032.json /app/data/pvpoke_gl_overall_79782032.json
COPY data/pvpoke_recommended_moves.json /app/data/pvpoke_recommended_moves.json
COPY data/pokemon_species_evolutions_20261019.json /app/data/pokemon_species_evolutions_20261019.json
COPY data/pvpoke_meta_presets.json /app/data/pvpoke_meta_presets.json
RUN python -c "from pvpoke_app_catalog import load_pvpoke_gl_update_info; info = load_pvpoke_gl_update_info(); assert info['status'] == 'ok' and 'MYSTICAL_FIRE' in info['moves'].get('clefable', [])"
RUN python -c "from pvpoke_flashcards import page; assert '/*CORE*/' not in page()"
RUN python -c "from pvpoke_team_battle_ui import HTML; assert 'function createBattleDiagnostics(' in HTML and '/*BATTLE_DIAGNOSTICS_ADAPTER*/' not in HTML"
RUN python -c "from pvpoke_meta_presets import bundled; assert any(p['id'] == 'pvpoke:fantasy' for p in bundled()['items'])"
# Fail deployment at build time instead of returning 500 from /app-api/low-score.
RUN python -c "from pvpoke_score_search import load_snapshot, evolution_descendants; assert len(load_snapshot()[1]) == 1153; assert len(evolution_descendants()) == 1025"
COPY nginx.conf.template /app/nginx.conf.template
COPY THIRD_PARTY_NOTICES.md /app/THIRD_PARTY_NOTICES.md
COPY start.sh /app/start.sh
COPY volume_bootstrap.sh /app/volume_bootstrap.sh
COPY tests/smoke_minior_direct.py /tmp/pvpoke-build-smoke.py
RUN chmod +x /app/start.sh /app/volume_bootstrap.sh && chown -R appuser:appuser /app
# The real build validates proxy configuration with the runtime's unprivileged UID.
USER appuser
RUN PORT=8787 python /app/pvpoke_proxy_config.py \
    && mkdir -p /tmp/pokemoniv-nginx/body /tmp/pokemoniv-nginx/proxy /tmp/pokemoniv-nginx/fastcgi /tmp/pokemoniv-nginx/uwsgi /tmp/pokemoniv-nginx/scgi \
    && nginx -t -e stderr -c /tmp/pokemoniv-nginx.conf \
    && PYTHONPATH=/app python /tmp/pvpoke-build-smoke.py \
    && python -m pip inspect > /app/runtime-python-packages.json \
    && dpkg-query -W > /app/runtime-os-packages.txt
# Initialize the root-owned Railway mount once, then drop to appuser.
USER root
CMD ["/app/volume_bootstrap.sh"]

# Browser binaries are isolated to a CI-only target, never the default deployment.
FROM runtime AS browser-check
RUN apt-get update && apt-get install -y --no-install-recommends chromium fonts-noto-core fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/* \
    && ln -sf /usr/bin/chromium /usr/local/bin/chromium-browser
FROM runtime AS production
