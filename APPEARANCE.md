# Post-match appearance model

The two ridge heads in `appearance-weights.json` use outline and locally
centred colour. Allied and opposing views have separate weights. The final
pass reuses verified opening crops, compares against other fights in the same
match and fills missing names only. It never feeds its own predictions into
the reference set or the optional study upload.

## Retraining

Use reviewed, permitted captures. Keep all crops, feature arrays, match
identifiers and private labels out of the repository. The optional server
study has a different feature format. Its rows cannot be used as these labels.

1. Resolve the start with `recordings.combat_slot` and require
   `unit_evidence.verified_opening`. Exclude obstructed views. For a second
   exposure use `opening_tracks.neighbors`, a stable two-sided scene, and a
   mutually unique stationary bar. Require the same icon strip for wearers.
   Reject near-identical frames and any ambiguous identity or item transfer.
2. For every verified label call `appearance_bank.features` on the RGB crop
   returned by `local_parts.crop`. Store a private NPZ with scalar `season`
   and `version` matching the catalog, plus arrays `game` (local match
   number), `uid` (catalog ID), `side` (0 or 1), `shape` (N × 2304) and
   `colour` (N × 300). All exposures of one match share its game number.
3. Evaluate `train_appearance.fit(ds, data, exclude=game)` on the excluded
   match for each game. Score original views only. Also compare the full
   pipeline on a new match that provided no training examples. Report named
   bars and linked holders separately from agreement with reviewed labels.
4. Run `python train_appearance.py private.npz --export appearance-weights.json`
   and `python -m unittest tests.test_appearance_bank`. Ship the weights
   only for the catalog season and version used in training.

## Adding reviewed examples

Use `python train_appearance.py private.npz --refine appearance-weights.json --export candidate.json`
to add newly reviewed views without requiring every previous screenshot.
Include a Boolean `reviewed` array of length N. Mark only new, unambiguous
observations as true. Use false for replay examples from earlier training.
Leave unknowns out entirely. Do not feed guesses back as confirmed names.

The offline update fits the difference between the old scores and the new
labels while penalizing changes on replay examples. It keeps the previous
feature means and leaves unchanged camera models untouched. Each batch must
be applied only once. Keep the previous model until comparison is complete.
For cross-validation, start with a fresh base excluding the evaluation game,
then exclude that same game in `refine`. Never use a published model trained
on the evaluation game as a held-out baseline.

## Training for small bar offsets

Run `python train_appearance.py private.npz --refine appearance-weights.json --align-enemy --export candidate.json`
for a single silhouette update. Use the same private arrays and Boolean
`reviewed` flags as above. Also include the following two arrays.

- `aligned` is a Boolean mask of eligible opponent crops. Select clear,
  reviewed originals and verified additional exposures. Leave it false
  for allied views and obstructed or unavailable crops.
- `shift` has shape N × 2304. Fill each eligible row with
  `train_appearance.aligned_shape(rgb)` from that exact crop and use zeros
  elsewhere. The helper averages the centre and four two-pixel offsets
  within the body mask. One crop still counts as one observation.

This keeps the class list, allied camera and opponent colour weights
unchanged. Add new classes separately. Recreate each base model without
the held-out game and call `refine_alignment(base, ds, data, exclude=game)`
with the same exclusion. Never split a row from its shifted features.
Report top-one rankings on original crops separately from accepted board
names. Run the final exported model against saved captures as an additional
regression check. Those captures may also be in the exported training set.

## Comparing a candidate offline

Use `appearance_gate.check` on final board predictions from the same set of
held-out matches. Build the labels from verified markers before running the
candidate. Keys are `Marker(local_game, round_key, side, x, y)` from the original
bars. Each label is a tuple of unit ID, middle-stage flag and wearer flag.
Pass separate maps from these keys to baseline and candidate IDs and the
complete list of expected local game numbers as `games`. A missing candidate
is a miss even if the entire round disappears. Reject a change if `passes` is
false. Check `improved` separately before reporting any gain. Recheck wearer
assignments and unlabelled cases by hand. The wearer group measures names at
marked wearers, not the correctness of every item slot.

Keep the evaluation data local. Unit tests use synthetic markers.
The player does not run this comparison or load a second model.

`appearance_gate.diagnose` separates unknown and incorrect names. Supply the
same frozen labels and predictions, training observations as triples of local
game number, side and unit ID, and each failed marker's standalone rank for
the true class. Use `None` for an unavailable rank. Use identical IDs in all
inputs. Fit each model with its evaluation game fully excluded before calling
this helper. The helper excludes all exposures of the held-out game from the
support counts, even for units tracked through multiple fights. A champion
seen only from the opposite side has no same-side support.

Use the `totals` counts for denominators, including correct names recognized
through other evidence. `breakdown` and `by_unit` count failures only.
Unseen, unscored, top-three and lower ranks describe gaps to investigate.
They do not establish causality. The wearer and middle-stage slices overlap.

## Testing independent round votes

`appearance_consensus` is an offline, post-match experiment. Collect views
from the frozen groups, opening textures and context **before** the last
appearance pass. Run that pass separately on a copy to obtain the baseline.
Use full roster IDs throughout. Supply a separate held-out bank per game.

```python
from appearance_consensus import collect, propose, score

views = []
for game, (groups, textures, context) in snapshots.items():
    views.extend(collect(game, groups, textures, roster, context))
trial = propose(views, baseline, banks)
report = score(labels, baseline, trial, games=snapshots)
```

Only existing gaps can receive proposals. Each other round of the same
game and camera needs at least three distinct direct names that survived
the final pass. Repeated names in one round are excluded. The existing
`appearance_bank.compare` rule checks agreement of shape and colour winners,
minimum scores of 0.50 and 0.40, and a 0.10 lead with 65/35 weighting.
Conflicting winners veto a proposal. Group near-clones connected by at
least 0.97 similarity in both heads and exclude the query's group. Two
independent groups must remain. Only the offline scorer reads labels.

Inspect `gaps[segment, reason]` and `support[segment, 'two_named']` to
separate missing references from ranking failures. The latter counts gaps
whose true ID was present in two eligible rounds before similarity checks.
`two_verified` also requires both references to have correct frozen labels.
These counts describe available evidence, not actual gains. Check the
numbers of incorrect and unverified references among those compared,
winning a vote and used in proposals. Reject an unchanged result or a
failed gate. Even an eligible trial needs new matches and manual review
before any player change. Do not add proposals back into training.

## Initial dataset

Five historical matches supplied 767 filtered primary examples, 186 further
exposures, and 10 wearers linked by at least two distinct finished items
and a unique result entry. The last two groups are weak labels. Of 963
observations, 430 are enemy views, including 90 mid-game enemy wearers.
Separate camera models cover 40 allied and 57 opposing IDs. Missing classes,
occlusion and low-confidence matches still leave unknowns.

## Checking post-match item ownership

Revision 7 in `lineup_review.py` runs `holder_continuity.complete` after the
appearance pass. Keep the order intact. Research samples and visual anchors
are frozen first. Each rule sees the same snapshots for its team, and
conflicting claims for a name or a slot are discarded. Only eligible combat
openings can contribute. The pass uses no image files, new logs or network calls.

For an opponent who completes an item, require matching evidence on both
sides of the fight, stable rank and location, and another caster retaining
a separate item. Disambiguate two starting-mana candidates only when
both cast and another slot has a distinct appearance match. When reopening
revision 4, keep its assignments but mask them as witnesses before applying
these two rules. Revision 6 adds `carry_links.proposals` to the same vote.
It checks a stable, unique item build across separate fights against
direct casts, teammate identities and starting mana. The older revision
5 estimates are masked on upgrade.

Revision 7 shares those fight snapshots with `opening_links.opening_votes`.
When reading revision 6 it masks earlier stage-prefixed predictions and
preserves their occupied slots. Reopening revision 7 does no further inference.
New placement estimates are never labels for the appearance model.

* A delayed rear portrait can explain one existing rack only in an unbroken
  combat view at the same coordinates. A weaker portrait also needs a prior
  two-star to three-star transition and a separate stable teammate inventory.
  Mark the delayed observation as equipped so the board renders just one unit.
* A growing build requires a casting owner, matching teammates and a second
  equipped caster. An emblem requires a second permanent item, stable peers
  and a separate casting wearer. Never infer or copy any inventory.
* A starting-mana hint for an equipped rear caster needs independent casting
  peers. For a repeated cast, the only open square must match the same position
  and a teammate must retain equipment. Require matching mana hints on both
  observations for a new wearer, or a separate appearance match and two
  shared teammate items for a bare square.

## Archived review images

Choose at most six eligible middle-stage frames before decoding. Take up to
one existing 48×48 crop per side in each, giving priority to unresolved item
holders. Store the index in the original gear points alongside the round,
side and JPEG. Do not reorder these points. Old three-field samples refer to
the first eligible central point for that side. Never link a preview to a
different round, camera cut, delayed marker or manually assigned name.
Prefer a visible, unidentified enemy wearer over frames with only identified
opponents. Keep the per-side limit even when multiple wearers are unknown.
If previews overflow the per-match limit, first try the patch dictionary alone
with the boards. If that also fails, try the previews without the dictionary
and finally the boards alone. Only one packet is uploaded. Keep these
private previews separate from study submissions.

The opponent review list binds each unresolved rack to its round, opening
capture, side, exact coordinates and ordered item IDs. Revalidate against the
current response before opening a tile or the unplaced list. A unique bar can
support a read-only suggestion even if projection onto the grid fails. Never
promote that suggestion to a name or a simulated unit on navigation.

For an unresolved rack, show a two- or three-star badge only as an estimate
in the inspection text. Keep it off the piece's rank fields. After recognition
and study selection, `display_opening_mana` can retain an integer percentage
for that opponent if the two existing readers agree on the same verified
opening. Both readers measure the same pixels. An empty bar is a visual clue
and cannot establish a champion's base mana or identity. Keep the full gauge
arrays transient. Do not backfill older archives from a later fight or a
comparison partner. Count newly visible clues separately from identified names.

When a new analysis replaces a compatible local cache, the TFT event log may
already have rotated. `retain_review_candidates` can recover a short list of
opponent names for manual inspection from the previous review of that exact
opening. Check the input key (or legacy cache timestamps and camera safety),
catalog revision, bar counts, item strip, range and measured mana. A previous
roster is not an independent spell observation. Keep these IDs in
`reviewCandidates`, separate from model suggestions. Never use them as
identities, labels, or inputs to automatic assignments. Suppress them after
corrections and flag candidates shared by multiple bars.

Both roster and actor tracking use the combat cutoff for ownership events.
Victory audio alone cannot identify an opposing caster. A rematch witness
must have a different stage and one matching actor for that champion in each
round. Never write actor identifiers into a report, cache or diagnostic.

To compare against revision 3, replay its result through `lineup_review.archived`
with the saved match and patch dictionary. For a fresh recording also compare
the full pipeline. Require no lost labels or newly wrong names in
`appearance_gate.check`. Report the number of named bars and linked item
holders separately from agreement with independent labels. A successfully
linked item holder can still have a mistaken name or item.

For a negative control, pair eligible openings from different matches within
the same patch and aspect ratio. Count cross-fight proposals separately from
single-round inferences. Keep the newest match out of rule development and
report its results even when unchanged.

Run `python -m unittest tests.test_holder_continuity tests.test_lineup_review tests.test_opening_links`
when changing matching thresholds, equipment provenance, or archive revisions.
