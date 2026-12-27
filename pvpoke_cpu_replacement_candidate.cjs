"use strict";
// Experiment only. No runtime caller and no change to the default live CPU.
// The optional assessor receives only the two already observed species IDs
// and the own known fast move; it must return an independently validated,
// public matchup band, not an exact damage estimate or future-action model.
function chooseReplacementCandidate(view, assessPublicBand) {
  const fallback = view.legal_actions.find((a) => /^switch_[0-2]$/.test(a)) ?? "wait";
  if (view.phase !== "replace" || fallback === "wait" || typeof assessPublicBand !== "function")
    return fallback;
  const { own, opponent } = view;
  const foe = opponent?.active_species;
  const members = own?.team;
  const fromAction = (action) => members?.[Number(action.at(-1))];
  const usable = (p) => p && Number.isFinite(p.hp) && Number.isFinite(p.max_hp) &&
    p.hp > 0 && p.hp <= p.max_hp && typeof p.fast_move === "string" &&
    typeof p.species === "string";
  const baseline = fromAction(fallback);
  if (!usable(baseline) || typeof foe !== "string") return fallback;
  const band = (p) => assessPublicBand(p.species, p.fast_move, foe);
  const baseBand = band(baseline);
  // Unknown and unfavorable assessments are not enough for a health-only override.
  if (baseBand !== "neutral" && baseBand !== "favorable") return fallback;
  let best = fallback, bestHp = baseline.hp / baseline.max_hp;
  for (const action of view.legal_actions) {
    if (action === fallback || !/^switch_[0-2]$/.test(action)) continue;
    const member = fromAction(action);
    if (!usable(member)) continue;
    const hp = member.hp / member.max_hp;
    if (hp < bestHp + .25 || band(member) !== baseBand) continue;
    best = action;
    bestHp = hp;
  }
  return best;
}
module.exports = { chooseReplacementCandidate };
