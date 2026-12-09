# Scene-Level Multi-shot Coverage Sequence

The structured screenplay planner originally emitted one importable DirectorPlan
per screenplay beat and attached coverage choices as metadata. This increment
turns those choices into an ordered, frame-accurate shot sequence.

## Endpoint

POST /api/v1/director/plan-screenplay-coverage

The request uses the existing structured screenplay contract and may include
coverage_selection, a mapping from each source beat shot_id to an ordered list
of selected coverage roles. If no selection is supplied, meaningful coverage
options are expanded in their editorial order. Dialogue with multiple
characters defaults to speaker close-up, listener reaction, then two-shot.
Action beats use the action master.

## Timebase and audio

All allocation occurs on integer video frames. Selected shot durations sum to
the exact frame count assigned to the source beat; there are no overlaps or
uncovered gaps. A beat too short to contain all selected cuts is rejected and
must be simplified or lengthened by the director.

Dialogue audio is one continuous source across the cuts. The planner does not
synthesize speech, create separate audio copies, or infer phoneme alignment.
The canonical audio timeline remains independent from visual coverage cuts.

## Native CelStudio boundary

Each sequence item carries a concrete DirectorPlan with a unique stable shot
ID, allocated duration, shot size, coverage role, and subject priority. The
CelStudio bridge maps supported shot sizes into native Stage camera center and
zoom keys. It uses the existing 2D/2.5D camera; it does not create a 3D camera
or change the native Puppet rig.

The batch Episode import validates every shot and the complete proposed script
before one revision-checked save. All sequence shot IDs must be explicitly
approved in the import request. Any unresolved bridge finding, native
validation diagnostic, or revision conflict rejects the whole batch without
saving a partial sequence.

Every plan remains review-required until the director explicitly approves it.
