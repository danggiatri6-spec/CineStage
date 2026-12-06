# Native CelStudio Puppet Hand IK

CineStage now contains a calibrated hand-target solver that uses the actual
CelStudio v2 Puppet rig rather than treating a DirectorIntent 3D point as an
arbitrary arm channel.

## Solver path

1. Compile the proposed screenplay in memory with the pinned
   `celstudio.v2.project.compile_script(script, project_root)` API.
2. Instantiate the native `celstudio.v2.stage.Stage` from that film.
3. Retrieve the shot's native `Performer` and its `Rig`.
4. Evaluate the performer at the requested event time and obtain the rig's
   actual `shoulder_l` / `shoulder_r` pose anchors.
5. Invert the actor root transform (position, scale, facing, squash/stretch
   and rotation) from the target Stage-space point.
6. Compensate for Puppet lean and the native far/right-arm anatomical offset.
7. Emit `arm_l_x/y` or `arm_r_x/y` as a native `Take.to` action. CelStudio's
   own Puppet `ik()` then computes elbow and hand placement and draws the
   limb curve.

This keeps the native rig responsible for the two-bone IK and art-specific
rendering. The solver rejects targets beyond the rig's documented stretch
limit rather than silently clamping a required contact into a false touch.

## Director targets currently supported

- A target with `point` and `frame: "world"`, projected using the explicit
  Director-to-CelStudio stage calibration.
- An entity target referencing another actor in the same shot, with an
  explicit Puppet anchor/body part. `left_hand` and `right_hand` map to
  native `hand_l` and `hand_r` anchors.

A hand's top-level target is treated as a start-of-shot pose. Timed hand events
use their interval start and declared transition duration (or 0.25 seconds).

Actor-local, camera, screen and object-local targets are not guessed. Neither
are unanchored entity body parts, finger articulation, grip states, collision
avoidance, two-hand constraints or physical contact forces. These require
additional coordinate-frame/asset metadata and are returned as review findings.

## Runtime and verification

This solver requires the real CelStudio Stage/Puppet runtime and its rendering
dependencies. The pure math tests use controlled fake rig/performer objects to
verify transform inversion, shoulder-relative offsets, far-arm compensation,
reach rejection and bridge integration. They do not claim a real production
character render has passed. A pinned upstream character asset integration
fixture is still required for visual acceptance.


## Paired two-person hand contact

For DirectorIntent interactions of type `touch`, `hold` or `support`, the
bridge can solve a conservative hand-to-hand contact when both participants
are blocked in the same shot and each endpoint explicitly names
`left_hand`/`hand_l` or `right_hand`/`hand_r`. The source and target
hands are sampled from native Performer anchors at the interaction start.
Their Stage-space midpoint becomes the shared contact target, and native IK
is solved independently for both actors.

The bridge appends neither action until both IK calls succeed. If either side
is unreachable, an anchor is missing, the interval is invalid, or the native
runtime is unavailable, the pair is rejected and a review finding is returned.
This is a paired endpoint approximation, not a physical hand collision,
finger-grip, force, or continuous contact solver. It does not yet implement
prop handoff, embraces, pushes or pulls; those remain explicit review items.


## Native prop handoff

The bridge supports a conservative `handoff` interaction when its
`prop_id` resolves to an existing CelStudio prop-library entry,
`source` and `target` identify two blocked actors with explicit hand
anchors, and `transfer_complete_at` falls inside the interaction interval.

At the interval start, both native hand anchors are resolved and both hands
are solved toward their shared Stage-space midpoint. The two IK actions are
committed only after both solutions succeed. The prop is represented by two
mutually exclusive instances of the same native prop asset: one anchored to
the source hand and one to the receiver hand. Their native `opacity` tracks
switch at the exact transfer boundary, while the native `attach` channel
keeps each instance on its actor's Puppet anchor. This uses CelStudio's
existing `Prop.anchor`, `attach`, and opacity rendering path.

The bridge rejects the whole handoff if either hand solve fails; no prop
instances or one-sided IK actions are emitted. The current implementation is
a deterministic timeline ownership switch, not a physics simulation. It does
not infer grip/finger articulation, prop collision, two-hand carrying,
placement on arbitrary surfaces, or a transfer trajectory for the prop mesh.
Those remain explicit director/solver work rather than guessed behavior.


## Prop possession state events

DirectorIntent `prop_state_events` with `owned_by_actor` or
`supported_by_actor` are also translated into native prop instances when the
prop id matches the CelStudio prop library. Each ownership segment attaches
the asset to the named actor's explicit left or right hand anchor; the next
state event closes the prior segment, and an ownership change switches the
visible instance at that timeline boundary. `unassigned` and
`in_transit` close an active ownership segment without inventing a holder.

Two-hand grips and `placed_at` states are not guessed: they produce review
findings until a two-anchor prop constraint or explicit scene-surface anchor
mapping is available. For a prop also described by a `handoff` interaction,
the handoff interaction owns the transfer track so the same prop is not
instantiated twice by both mechanisms.
